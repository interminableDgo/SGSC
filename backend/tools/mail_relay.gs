// Relevo de correo de SIESAS en Google Apps Script.
// La API lo usa cuando el alojamiento bloquea los puertos SMTP (por ejemplo, Render gratuito).
// Se publica como aplicación web desde la cuenta remitente: «Ejecutar como: yo», «Acceso: cualquier usuario».
// Sustituye CAMBIA_ESTA_CLAVE por el mismo valor de la variable MAIL_RELAY_SECRET de la API.
const SECRET = 'CAMBIA_ESTA_CLAVE';

function doPost(e) {
  let datos;
  try {
    datos = JSON.parse(e.postData.contents);
  } catch (error) {
    return responder({ ok: false, error: 'json' });
  }
  if (!SECRET || SECRET === 'CAMBIA_ESTA_CLAVE' || datos.secret !== SECRET) {
    return responder({ ok: false, error: 'forbidden' });
  }
  const imagenes = {};
  (datos.images || []).forEach(function (i) {
    imagenes[i.cid] = Utilities.newBlob(Utilities.base64Decode(i.data), i.type, i.name);
  });
  const opciones = { to: datos.to, subject: datos.subject, body: datos.text || '', name: datos.name || 'SIESAS', inlineImages: imagenes };
  if (datos.html) opciones.htmlBody = datos.html;
  MailApp.sendEmail(opciones);
  return responder({ ok: true });
}

function responder(objeto) {
  return ContentService.createTextOutput(JSON.stringify(objeto)).setMimeType(ContentService.MimeType.JSON);
}
