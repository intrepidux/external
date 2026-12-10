from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import requests
import logging
import base64
import json
from datetime import datetime, date
#from odoo.addons.l10n_do_webpos_fe_base.utils.xml_base import XmlInterface

_logger = logging.getLogger(__name__)

class MyXMLData(models.Model):
    _name = 'my.xml.data'
    _description = 'Maneja el procesamiento de documento XML '

    @staticmethod
    def _webpos_sanitize_api_text(value):
        if value in (None, False):
            return value
        return str(value).strip().replace('\r', '').replace('\n', '')

    _prefijo_factura = 'F'
    _prefijo_nota_credito = 'C'
    _prefijo_nota_debito = 'D'
    _prefijo_no_fiscal = 'N'
    
    name = fields.Char(string='Name')
    xml_data = fields.Text(string='XML Data', default="<xml> probando</xml>")
    status = fields.Selection([
        ('pending', 'Por enviar'),
        ('sent', 'Enviado'),
        ('error', 'Error'),
        ('procesed', 'Procesado')
    ], default='pending', string='Status')
    state = fields.Selection([('to_send', 'To Send'), ('sent', 'Sent'), ('to_cancel', 'To Cancel'), ('cancelled', 'Cancelled')])
    error = fields.Text(string='Error Message')
    company_id = fields.Many2one('res.company', string='Company', required=True, default=lambda self: self.env.company)
    account_move_id = fields.Many2one('account.move', string='Cuenta de Movimiento')
    l10n_do_ncf_type = fields.Char(string='l10n_do_ncf_type')
 
    # Field for binary download
    xml_file_binary = fields.Binary(string="XML File", compute='_compute_xml_file_binary', store=False)

    @api.depends('xml_data')
    def _compute_xml_file_binary(self):
        for record in self:
            if record.xml_data:
                record.xml_file_binary = base64.b64encode(record.xml_data.encode('utf-8'))
            else:
                record.xml_file_binary = False

    # Campos de webpos.document response api
    cufe = fields.Char(string='CUFE', default='NOT SET')
    doc_type = fields.Char(string='Tipo de Documento', default='NOT SET')
    doc_date = fields.Date(string='Fecha de Documento')
    company_lic_cod = fields.Char(string='Código de Licencia', default='NOT SET')
    company_ruc = fields.Char(string='RUC de la Empresa', default='NOT SET')
    branch_cod = fields.Char(string='Código de Sucursal', default='NOT SET')
    pos_cod = fields.Char(string='Código de POS', default='NOT SET')
    fe_number = fields.Char(string='Número FE', default='NOT SET')
    authorized = fields.Boolean(string='Autorizado')
    auth_number = fields.Char(string='Número de Autorización', default='NOT SET')
    auth_date = fields.Date(string='Fecha de Autorización')
    xml = fields.Text(string="XML ECF")
    pdf = fields.Binary(string='PDF Data')
    date_rec = fields.Date(string='Fecha de Recepción')
    system_ref = fields.Char(string='Referencia del Sistema', default='NOT SET')
    doc_affected_ref = fields.Char(string='Referencia del Documento Afectado', default='NOT SET')
    sub_doc_type = fields.Char(string='Subtipo de Documento', default='NOT SET')

    qr_code = fields.Char(string="QR Code")
    qr_l1 = fields.Char(string="Código de Seguridad")
    qr_l2 = fields.Char(string="Fecha Firma Digital")
    xml_webpos = fields.Text(string="XML WebPOS")
    sub_total = fields.Float(string="Subtotal")
    tax_total = fields.Float(string="Total de ITBIS")
    total = fields.Float(string="Monto Total")
    sbt0 = fields.Float(string="Subtotal 0")
    sbt1 = fields.Float(string="Subtotal 1")
    sbt2 = fields.Float(string="Subtotal 2")
    sbt3 = fields.Float(string="Subtotal 3")
    tax1 = fields.Float(string="Impuesto 1")
    tax2 = fields.Float(string="Impuesto 2")
    tax3 = fields.Float(string="Impuesto 3")
    dgi_resp = fields.Text(string="Respuesta DGI")
    dgi_err_msg = fields.Text(string="Mensaje de Error DGI")
    sts = fields.Integer(string="Estado")
    dgi_sts = fields.Integer(string="Estado DGI")
    dgi_status = fields.Char(string="Estado DGI (Texto)", default="NO ENVIADO")
    json_response_sent = fields.Text(string='Res JSON(envio)')
    json_response = fields.Text(string='Res JSON(recibido)')

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            for field in ('qr_code', 'qr_l1', 'qr_l2'):
                if field in vals:
                    vals[field] = self._webpos_sanitize_api_text(vals[field])
        return super().create(vals_list)

    def write(self, vals):
        for field in ('qr_code', 'qr_l1', 'qr_l2'):
            if field in vals:
                vals[field] = self._webpos_sanitize_api_text(vals[field])
        return super().write(vals)
 
    def _serialize_datetime_data(self, data):
        """
        Recursively convert datetime objects to strings in nested data structures
        to ensure JSON serialization compatibility.
        """
        if isinstance(data, (datetime, date)):
            return data.strftime('%Y-%m-%d %H:%M:%S') if isinstance(data, datetime) else data.strftime('%Y-%m-%d')
        elif isinstance(data, dict):
            return {key: self._serialize_datetime_data(value) for key, value in data.items()}
        elif isinstance(data, list):
            return [self._serialize_datetime_data(item) for item in data]
        elif isinstance(data, tuple):
            return tuple(self._serialize_datetime_data(item) for item in data)
        else:
            return data

    # @api.model
    # def create(self, vals):
    #     try:
    #         # Crea el registro usando el método padre
    #         record = super(MyXMLData, self).create(vals)
            
    #         # Guarda y envía el XML
    #         self.save_and_send_xml()
            
    #         # Registro en el log
    #         _logger.info(f'Registro creado: {record.id}')
            
    #         return record
    #     except Exception as e:
    #         _logger.error(f'Error al crear el registro xml.data: {e}')
    #         raise  
    
    
    
    def action_download_json(self):
        self.ensure_one()  # Asegúrate de que solo haya un registro
        json_data = self.json_response
        
        if not json_data:
            raise UserError("No hay datos JSON para descargar.")

        # Convertir el texto JSON a bytes
        json_bytes = json_data.encode('utf-8')
        
        # Crear el archivo base64 para la descarga
        json_base64 = base64.b64encode(json_bytes).decode('utf-8')

        return {
            'type': 'ir.actions.act_url',
            'url': 'data:application/json;base64,' + json_base64,
            'target': 'new',
            'name': 'Descargar JSON',
        }


    def _webpos_is_business_rejection(self):
        """True si WebPOS recibió el XML pero lo rechazó (no reintentar en cron)."""
        self.ensure_one()
        raw = self.json_response_sent
        if not raw:
            return False
        try:
            data = json.loads(raw)
        except (ValueError, TypeError):
            return False
        if not isinstance(data, dict):
            return False
        return bool(data.get('received')) and not data.get('accepted')

    @api.model
    def _webpos_is_dgii_refused(self, response_data):
        """
        True when verify_status indicates DGII rejected the e-CF (not WebPOS send rejection).

        Observed / expected dgiStatus values include 'Rechazado'; pending uses e.g. EnProceso.
        """
        if not response_data or not isinstance(response_data, dict):
            return False

        dgi_status = (response_data.get('dgiStatus') or '').strip()
        if dgi_status and 'rechaz' in dgi_status.lower():
            return True

        authorized = response_data.get('authorized')
        if authorized is True:
            return False

        dgi_err_msg = (response_data.get('dgiErrMsg') or '').strip()
        if authorized is False and (dgi_err_msg or dgi_status):
            if dgi_status and 'proceso' in dgi_status.lower():
                return False
            return True

        return False

    def _webpos_dgii_refusal_reason(self, response_data):
        """Human-readable reason for DGII refusal (verify payload)."""
        if not isinstance(response_data, dict):
            return ''
        parts = []
        dgi_status = (response_data.get('dgiStatus') or '').strip()
        dgi_err_msg = (response_data.get('dgiErrMsg') or '').strip()
        if dgi_status:
            parts.append(dgi_status)
        if dgi_err_msg:
            parts.append(dgi_err_msg)
        return ' — '.join(parts)

    @api.model
    def cron_webpos_followup(self):
        """Verifica envíos pendientes y reintenta errores técnicos (no rechazos de negocio)."""
        cr = self.env.cr
        batch_limit = 20

        to_verify = self.search([
            ('status', '=', 'sent'),
            ('account_move_id.state', '=', 'posted'),
        ], limit=batch_limit)
        for rec in to_verify:
            try:
                rec.verify_sent_encf(raise_on_error=False)
                cr.commit()
            except Exception as e:
                cr.rollback()
                _logger.error('WebPOS cron verify failed for xml %s: %s', rec.id, e)

        to_retry = self.search([
            ('status', '=', 'error'),
            ('account_move_id.state', '=', 'posted'),
        ], limit=batch_limit)
        for rec in to_retry:
            if rec._webpos_is_business_rejection():
                continue
            try:
                if rec.save_and_send_xml(raise_on_error=False) and rec.status == 'sent':
                    rec.verify_sent_encf(raise_on_error=False)
                cr.commit()
            except Exception as e:
                cr.rollback()
                _logger.error('WebPOS cron resend failed for xml %s: %s', rec.id, e)

    def save_and_send_xml(self, raise_on_error=True):
        ''' 
        Refactored: Calls the webpos_api endpoint to send XML and updates the record with the response.
        Returns True if accepted by WebPOS, False on technical/business failure (unless raise_on_error).
        '''
        cre = self.company_id.fe_webpos_id     
        cre = cre.filtered(lambda p: p.active)
        if not cre:
            msg = _('No hay ambiente activo configurado en esta compañia.')
            if raise_on_error:
                raise UserError(msg)
            return False
         
        api_credentials = {
            'url_base': cre.url_base,
            'name': cre.name,
            'companyLicCod': cre.companyLicCod,
            'apk': cre.apk,
            'company_rnc': self.env['webpos.gate']._normalize_rnc(self.company_id.vat) if self.company_id.vat else '',
        }
        xml_content = self.xml_data if self.xml_data else ""
        if not xml_content:
            msg = _('No hay datos XML para enviar.')
            if raise_on_error:
                raise UserError(msg)
            return False

        # Get the API URL from system parameters or use default
        api_base_url = self.env['ir.config_parameter'].sudo().get_param('webpos_api.base_url', 'http://localhost:8069')
        api_url = f'{api_base_url}/send_xml'
        
        # Prepare payload in JSON-RPC format
        payload = {
            'jsonrpc': '2.0',
            'method': 'call',
            'params': {
                'xml_content': xml_content,
                'api_credentials': api_credentials,
            },
            'id': self.id or 1,
        }
        
        headers = {
            'Content-Type': 'application/json',
        }
        
        try:
            response = requests.post(api_url, json=payload, headers=headers, timeout=30)
            response.raise_for_status()
            response_jsonrpc = response.json()
            
            # Check for JSON-RPC errors
            if 'error' in response_jsonrpc:
                error_details = response_jsonrpc['error']
                _logger.error('API returned JSON-RPC error: %s', error_details)
                self.status = 'error'
                msg = _('API Error: %s') % error_details.get('message', 'Unknown JSON-RPC error')
                if raise_on_error:
                    raise UserError(msg)
                return False
            
            response_data = response_jsonrpc.get('result', {}) or {}
            if response_data.get('error'):
                msg = response_data['error']
                self.status = 'error'
                if raise_on_error:
                    raise UserError(msg)
                return False

            if response_data.get('received') is True and response_data.get('accepted') is True:
                self.status = 'sent'
                _logger.info("XML enviado exitosamente: %s", self.name)
                self.json_response_sent = json.dumps(response_data)
                return True

            self.status = 'error'
            self.json_response_sent = json.dumps(response_data)
            _logger.error('Error al enviar XML: %s', response_data)
            self.dgi_err_msg = response_data.get("dgiErrMsg")
            msg = self.dgi_err_msg or _('Documento rechazado por WebPOS')
            if raise_on_error:
                raise UserError(msg)
            return False
                
        except requests.exceptions.Timeout:
            self.status = 'error'
            _logger.error('Timeout al enviar XML')
            msg = _('Timeout: La API no respondió en 30 segundos')
            if raise_on_error:
                raise UserError(msg)
            return False
        except requests.exceptions.ConnectionError:
            self.status = 'error'
            _logger.error('Error de conexión con la API en %s', api_url)
            msg = _('Error de conexión: No se pudo conectar a la API en %s') % api_url
            if raise_on_error:
                raise UserError(msg)
            return False
        except requests.exceptions.RequestException as e:
            self.status = 'error'
            _logger.error('Error en la conexión a la API: %s', str(e))
            msg = _('Error en la conexión a la API: %s') % str(e)
            if raise_on_error:
                raise UserError(msg)
            return False
        except json.JSONDecodeError as e:
            self.status = 'error'
            _logger.error('Respuesta JSON inválida de la API: %s', str(e))
            msg = _('Respuesta JSON inválida de la API')
            if raise_on_error:
                raise UserError(msg)
            return False
          
    def verify_sent_encf(self, raise_on_error=True):
        ''' 
        Refactored: Calls the webpos_api endpoint to verify document status and updates the record with the response.
        Returns True when verification data is received.
        '''
        document_number = self.account_move_id.l10n_latam_document_number
        if not document_number:
            msg = _("El número de documento no está definido.")
            if raise_on_error:
                raise UserError(msg)
            return False
        cre = self.company_id.fe_webpos_id     
        cre = cre.filtered(lambda p: p.active)
        if not cre:
            msg = _('No hay ambiente activo configurado en esta compañia.')
            if raise_on_error:
                raise UserError(msg)
            return False
            
        api_credentials = {
            'url_base': cre.url_base,
            'name': cre.name,
            'companyLicCod': cre.companyLicCod,
            'apk': cre.apk,
            'company_rnc': self.env['webpos.gate']._normalize_rnc(self.company_id.vat) if self.company_id.vat else '',
        }
        
        # Get the API URL from system parameters or use default
        api_base_url = self.env['ir.config_parameter'].sudo().get_param('webpos_api.base_url', 'http://localhost:8069')
        api_url = f'{api_base_url}/verify_status'

        # Prepare payload in JSON-RPC format
        payload = {
            'jsonrpc': '2.0',
            'method': 'call',
            'params': {
                'api_credentials': api_credentials,
                'document_number': document_number,
                'cufe': self.cufe or '',
            },
            'id': self.id or 1,
        }

        headers = {
            'Content-Type': 'application/json',
        }

        try:
            response = requests.post(api_url, json=payload, headers=headers, timeout=30)
            response.raise_for_status()
            response_jsonrpc = response.json()

            # Extract result from JSON-RPC response
            response_data = response_jsonrpc.get('result')

            # Check for API errors
            if isinstance(response_data, dict) and 'error' in response_data:
                error_details = response_data['error']
                _logger.error('API returned error: %s', error_details)
                self.status = 'error'
                msg = _('API Error: %s') % error_details
                if raise_on_error:
                    raise UserError(msg)
                return False
            
            if response_data:
                self.status = 'procesed'
                _logger.info("XML verificado exitosamente: %s", self.name)
                self.json_response = json.dumps(response_data)
                # Update fields from response
                self.cufe = response_data.get('cufe')
                self.doc_type = response_data.get('docType')
                self.doc_date = response_data.get('docDate')
                self.company_lic_cod = response_data.get('companyLicCod')
                self.company_ruc = response_data.get('companyRuc')
                self.branch_cod = response_data.get('branchCod')
                self.pos_cod = response_data.get('posCod')
                self.fe_number = response_data.get('feNumber')
                self.authorized = response_data.get('authorized')
                self.auth_number = response_data.get('authNumber')
                self.auth_date = response_data.get('authDate')
                self.pdf = response_data.get('pdf')
                self.xml = response_data.get('xml')
                self.date_rec = response_data.get('dateRec')
                self.system_ref = response_data.get('system_ref')
                self.doc_affected_ref = response_data.get('docAffectedRef')
                self.sub_doc_type = response_data.get('subDocType')
                self.qr_code = self._webpos_sanitize_api_text(response_data.get('qrCode'))
                self.qr_l1 = self._webpos_sanitize_api_text(response_data.get('qrL1'))
                self.qr_l2 = self._webpos_sanitize_api_text(response_data.get('qrL2'))
                self.xml_webpos = response_data.get('xmlWebPOS')
                self.sub_total = response_data.get('subTotal')
                self.tax_total = response_data.get('taxTotal')
                self.total = response_data.get('total')
                self.sbt0 = response_data.get('sbt0')
                self.sbt1 = response_data.get('sbt1')
                self.sbt2 = response_data.get('sbt2')
                self.sbt3 = response_data.get('sbt3')
                self.tax1 = response_data.get('tax1')
                self.tax2 = response_data.get('tax2')
                self.tax3 = response_data.get('tax3')
                self.dgi_resp = response_data.get('dgiResp')
                self.dgi_err_msg = response_data.get('dgiErrMsg')
                self.sts = response_data.get('sts')
                self.dgi_sts = response_data.get('dgiSts')
                self.dgi_status = response_data.get('dgiStatus')

                # Update invoice fields for electronic webpos invoices
                move = self.account_move_id
                if move and move.journal_id.is_webpos and move._webpos_is_ecf_invoice():
                    invoice_updates = {}
                    if response_data.get('qrL1'):  # Security code
                        security_code = response_data.get('qrL1').split(': ', 1)[1] if ': ' in response_data.get('qrL1') else response_data.get('qrL1')
                        if 'l10n_do_ecf_security_code' in move._fields:
                            invoice_updates['l10n_do_ecf_security_code'] = security_code
                    if response_data.get('qrL2'):  # Sign date
                        try:
                            from datetime import datetime
                            date_str = response_data.get('qrL2').split(': ', 1)[1] if ': ' in response_data.get('qrL2') else response_data.get('qrL2')
                            sign_date = datetime.strptime(date_str, '%d-%m-%Y %H:%M:%S')
                            if 'l10n_do_ecf_sign_date' in move._fields:
                                invoice_updates['l10n_do_ecf_sign_date'] = sign_date
                        except (ValueError, TypeError, IndexError):
                            _logger.warning("Could not parse sign date: %s", response_data.get('qrL2'))

                    if invoice_updates:
                        move.write(invoice_updates)
                        _logger.info("Updated invoice %s with verification data: %s", move.id, invoice_updates)

                if self._webpos_is_dgii_refused(response_data):
                    reason = self._webpos_dgii_refusal_reason(response_data)
                    self.status = 'error'
                    _logger.warning(
                        'WebPOS verify: DGII refused document %s (move %s): %s',
                        self.name,
                        move.id if move else None,
                        reason,
                    )
                    self.message_post(body=_(
                        'Verificación DGII: documento rechazado. %s',
                        reason or _('Sin detalle'),
                    ))
                    if move:
                        move._webpos_cancel_on_dgii_refusal(reason)
                    msg = reason or _('Documento rechazado por la DGII')
                    if raise_on_error:
                        raise UserError(msg)
                    return False

                return True

            self.status = 'error'
            self.json_response = json.dumps(response_data)
            _logger.error('No se recibieron datos en la respuesta de verificación')
            if raise_on_error:
                raise UserError(_('No se recibieron datos en la respuesta de verificación'))
            return False
                
        except requests.exceptions.Timeout:
            self.status = 'error'
            _logger.error('Timeout al verificar XML')
            msg = _('Timeout: La API no respondió en 30 segundos')
            if raise_on_error:
                raise UserError(msg)
            return False
        except requests.exceptions.ConnectionError:
            self.status = 'error'
            _logger.error('Error de conexión con la API en %s', api_url)
            msg = _('Error de conexión: No se pudo conectar a la API en %s') % api_url
            if raise_on_error:
                raise UserError(msg)
            return False
        except requests.exceptions.RequestException as e:
            self.status = 'error'
            _logger.error('Error en la conexión a la API: %s', str(e))
            msg = _('Error en la conexión a la API: %s') % str(e)
            if raise_on_error:
                raise UserError(msg)
            return False
        except json.JSONDecodeError as e:
            self.status = 'error'
            _logger.error('Respuesta JSON inválida de la API: %s', str(e))
            msg = _('Respuesta JSON inválida de la API')
            if raise_on_error:
                raise UserError(msg)
            return False

    def action_resend_xml(self):
        # Lógica para reenviar el XML

        self.save_and_send_xml()

    def action_verify_sent_encf(self):
        # Lógica para reenviar el XML
        self.verify_sent_encf()

    def rebuild_xml_to_send(self):
        invoice = self.account_move_id
        if not invoice:
            raise UserError("No associated invoice record found.")

        type_document = invoice.doc_type_E(invoice)
        api_data = invoice._webpos_generate_xml_api_data(type_document)

        try:
            response_jsonrpc = invoice._call_webpos_api('/generate_xml', api_data)
            response_data = invoice._webpos_api_result_payload(response_jsonrpc)

            if not response_data:
                _logger.error('No result data in API response: %s', response_jsonrpc)
                raise UserError(_('No result data received from XML generation API'))

            if response_data.get('xml_content'):
                self.xml_data = response_data['xml_content']
                _logger.info("XML generated successfully by webpos_api for record: %s", self.name)

                # Optionally store the filename if provided
                if response_data.get('xml_name'):
                    # You could add a field to store the filename if needed
                    pass

            elif response_data.get('error'):
                # Handle API-level errors (not JSON-RPC errors)
                error_message = response_data['error']
                _logger.error('Error generating XML via webpos_api: %s', error_message)
                raise UserError(_('Error generating XML: %s') % error_message)
            else:
                _logger.error('Unexpected API response format: %s', response_data)
                raise UserError(_('Unexpected response format from XML generation API'))

        except UserError:
            raise
        except Exception as e:
            _logger.error('An unexpected error occurred during XML generation API call: %s', str(e))
            raise UserError(_('An unexpected error occurred during XML generation: %s') % str(e))

    def test_api_connection(self):
        """Test API connectivity by calling the test endpoint."""
        api_base_url = self.env['ir.config_parameter'].sudo().get_param('webpos_api.base_url', 'http://localhost:8069')
        api_url = f'{api_base_url}/test'
        try:
            response = requests.get(api_url, timeout=10)
            response.raise_for_status()
            return {"success": True, "message": "Conexión API OK"}
        except requests.ConnectionError:
            return {"success": False, "error": "Error de conexión al API (proxy/red)"}
        except requests.Timeout:
            return {"success": False, "error": "Timeout al conectar con API"}
        except requests.HTTPError as e:
            return {"success": False, "error": f"Error HTTP API: {e}"}
        except Exception as e:
            return {"success": False, "error": f"Error inesperado: {e}"}

    def doc_type_E(self,doc_string):
        # Verificamos que el string tenga el formato esperado
        if len(doc_string) >= 13:  # E + 10 dígitos
            # Extraemos el segundo y tercer carácter (índices 1 y 2)
            result = doc_string[1:3]  # Esto devuelve los caracteres en los índices 1 y 2
            return result
        return "FF"
