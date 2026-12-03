import base64
import json
import os
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid, parseaddr
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from fastapi import HTTPException
from app.services.email_template import LOGO_PATH, render_reset_email, reset_plain_text


def _transporte_configurado():
    """Hay forma de enviar: servidor SMTP o relevo HTTPS (para alojamientos que bloquean los puertos SMTP)."""
    relay = os.getenv('MAIL_RELAY_URL') and os.getenv('MAIL_RELAY_SECRET')
    return bool((os.getenv('SMTP_HOST') or relay) and os.getenv('SMTP_FROM'))


def mail_configured():
    return bool(_transporte_configurado() and os.getenv('RESET_URL'))


def build_reset_message(address, token):
    if not mail_configured():
        raise HTTPException(503, 'El servicio de recuperación por correo no está disponible.')
    message = EmailMessage()
    message['Subject'] = 'Recupera tu acceso a SIESAS'
    display, sender = parseaddr(os.environ['SMTP_FROM'])
    message['From'] = formataddr((display or os.getenv('SMTP_FROM_NAME', 'SIESAS · Gobierno de Nuevo León'), sender))
    message['To'] = address
    message['Date'] = formatdate(localtime=False)
    message['Message-ID'] = make_msgid(domain=sender.rsplit('@', 1)[-1])
    base = urlsplit(os.environ['RESET_URL'])
    params = [(key, value) for key, value in parse_qsl(base.query) if key != 'reset_token']
    params.append(('reset_token', token))
    link = urlunsplit(base._replace(query=urlencode(params)))
    message.make_related()
    body = EmailMessage()
    body.set_content(reset_plain_text(link))
    # A unique, fully qualified Content-ID lets mail clients resolve the image.
    logo_cid = make_msgid(domain=sender.rsplit('@', 1)[-1])
    body.add_alternative(render_reset_email(link, logo_src=f'cid:{logo_cid[1:-1]}'), subtype='html')
    body_cid = make_msgid(domain=sender.rsplit('@', 1)[-1])
    body['Content-ID'] = body_cid
    message.attach(body)
    message.add_related(LOGO_PATH.read_bytes(), maintype='image', subtype='png', cid=logo_cid, disposition='inline', filename='siesas-nuevo-leon.png')
    message.get_payload()[-1]['X-Attachment-Id'] = logo_cid[1:-1]
    message.set_param('type', 'multipart/alternative')
    message.set_param('start', body_cid)
    return message


def send_reset(address, token):
    enviar(build_reset_message(address, token))


def smtp_configurado():
    return _transporte_configurado()


def mensaje_codigo_ciudadano(address, codigo, minutos):
    """Correo con el código para restablecer la contraseña de la app del Ciudadano."""
    if not smtp_configurado():
        raise HTTPException(503, 'El servicio de recuperación por correo no está disponible.')
    message = EmailMessage()
    message['Subject'] = f'{codigo} es tu código para recuperar tu cuenta de SIEASAS'
    display, sender = parseaddr(os.environ['SMTP_FROM'])
    message['From'] = formataddr((display or os.getenv('SMTP_FROM_NAME', 'SIESAS · Gobierno de Nuevo León'), sender))
    message['To'] = address
    message['Date'] = formatdate(localtime=False)
    message['Message-ID'] = make_msgid(domain=sender.rsplit('@', 1)[-1])
    message.set_content(f'''SIEASAS · Secretaría de Salud
Gobierno de Nuevo León

RECUPERA TU CUENTA

Recibimos una solicitud para restablecer la contraseña de tu cuenta de la app SIEASAS Ciudadano.
Escribe este código en la app:

{codigo}

El código vence en {minutos} minutos y solo se puede usar una vez.

Si no solicitaste este cambio, ignora este correo. Tu contraseña permanecerá igual.

Mensaje automático. Nunca te pediremos tu contraseña por correo.
''')
    message.add_alternative(f'''<!doctype html><html lang="es"><body style="margin:0;background:#f4f6f8;font-family:Arial,Helvetica,sans-serif;color:#1f2a37">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="padding:24px 12px"><tr><td align="center">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:480px;background:#ffffff;border-radius:12px;padding:28px">
<tr><td style="font-size:12px;letter-spacing:.08em;color:#ff8200;font-weight:bold">SIEASAS · CIUDADANO</td></tr>
<tr><td style="padding-top:8px;font-size:22px;font-weight:bold">Recupera tu cuenta</td></tr>
<tr><td style="padding-top:12px;font-size:15px;line-height:1.5">Recibimos una solicitud para restablecer la contraseña de tu cuenta. Escribe este código en la app:</td></tr>
<tr><td align="center" style="padding:20px 0"><span style="display:inline-block;font-size:32px;letter-spacing:8px;font-weight:bold;background:#f4f6f8;border-radius:8px;padding:12px 20px">{codigo}</span></td></tr>
<tr><td style="font-size:14px;line-height:1.5;color:#4b5563">El código vence en {minutos} minutos y solo se puede usar una vez. Si no solicitaste este cambio, ignora este correo; tu contraseña permanecerá igual.</td></tr>
<tr><td style="padding-top:20px;font-size:12px;color:#6b7280">Secretaría de Salud · Gobierno de Nuevo León. Mensaje automático: nunca te pediremos tu contraseña por correo.</td></tr>
</table></td></tr></table></body></html>''', subtype='html')
    return message


def enviar(message):
    relay = os.getenv('MAIL_RELAY_URL')
    if relay:
        _enviar_por_relevo(message, relay)
        return
    secure = os.getenv('SMTP_SSL', 'false').lower() == 'true'
    host = os.environ['SMTP_HOST']
    port = int(os.getenv('SMTP_PORT', '465' if secure else '587'))
    # Ambas ramas validan el certificado del servidor con el contexto TLS por defecto.
    context = ssl.create_default_context()
    if secure:
        with smtplib.SMTP_SSL(host, port, timeout=15, context=context) as smtp:
            _autenticar_y_enviar(smtp, message)
    else:
        with smtplib.SMTP(host, port, timeout=15) as smtp:
            smtp.starttls(context=context)
            _autenticar_y_enviar(smtp, message)


def _autenticar_y_enviar(smtp, message):
    if os.getenv('SMTP_USER'):
        smtp.login(os.environ['SMTP_USER'], os.environ.get('SMTP_PASSWORD', ''))
    smtp.send_message(message)


def _enviar_por_relevo(message, url):
    """Envía el mensaje mediante un relevo HTTPS (Google Apps Script de la cuenta remitente).

    Sirve cuando el alojamiento bloquea los puertos SMTP. Las imágenes incrustadas se mandan
    con identificadores simples y el HTML se ajusta para seguir apuntando a ellas.
    """
    texto = html = None
    imagenes = []
    for parte in message.walk():
        if parte.is_multipart():
            continue
        tipo = parte.get_content_type()
        if tipo == 'text/plain' and texto is None:
            texto = parte.get_content()
        elif tipo == 'text/html' and html is None:
            html = parte.get_content()
        elif parte.get_content_maintype() == 'image':
            clave = f'img{len(imagenes)}'
            imagenes.append({'cid': clave, 'original': (parte.get('Content-ID') or '').strip('<>'),
                             'type': tipo, 'name': parte.get_filename() or clave,
                             'data': base64.b64encode(parte.get_payload(decode=True)).decode('ascii')})
    for imagen in imagenes:
        if html and imagen['original']:
            html = html.replace('cid:' + imagen['original'], 'cid:' + imagen['cid'])
    nombre, _ = parseaddr(message['From'])
    datos = {
        'secret': os.environ['MAIL_RELAY_SECRET'],
        'to': message['To'],
        'subject': str(message['Subject']),
        'text': texto or '',
        'html': html,
        'name': nombre or os.getenv('SMTP_FROM_NAME', 'SIESAS · Gobierno de Nuevo León'),
        'images': [{k: v for k, v in i.items() if k != 'original'} for i in imagenes],
    }
    peticion = urllib.request.Request(url, data=json.dumps(datos).encode('utf-8'),
                                      headers={'Content-Type': 'application/json'}, method='POST')
    with urllib.request.urlopen(peticion, timeout=30) as respuesta:
        cuerpo = json.loads(respuesta.read().decode('utf-8') or '{}')
    if not cuerpo.get('ok'):
        raise RuntimeError('El relevo de correo no confirmó el envío.')
