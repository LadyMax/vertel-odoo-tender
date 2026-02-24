from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
import logging

_logger = logging.getLogger(__name__)

class CrmLead(models.Model):
    _inherit = 'crm.lead'

    relevant = fields.Boolean(
        string='Relevant',
        default=False,
        help='Is this lead relevant according to AI analysis'
    )
    ai_category = fields.Char(
        string='AI Category',
        size=100,
        help='Lead category determined by AI analysis'
    )
    score = fields.Float(
        string='Score',
        default=0.0,
        help='Lead scoring value from AI analysis'
    )
    reason = fields.Char(
        string='Reason',
        size=200,
        help='Reason for lead classification from AI'
    )
    action = fields.Char(
        string=' Recommended Action',
        readonly=True
    )
    def action_run_ai_analysis(self):
        self.ensure_one()
        try:
            _logger.info(f"Running AI analysis for lead {self.name}")
            ai_quest = self.env['ai.quest'].search([], limit=1)
            if not ai_quest:
                raise ValidationError(_("AI Quest not found"))

            lead_data = {
                'name': self.name,
                'email_from': self.email_from or '',
                'partner_name': self.partner_name or '',
                'description': self._description or '',
            }

            result = ai_quest.analyze_lead(lead_data)

            self.write({
                'relevant': result.get('relevant', False),
                'ai_category': result.get('category', ''),
                'score': result.get('score', 0.0),
                'reason': result.get('reason', ''),
                'action': result.get('action', 'Manual review')
            })

            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'title': _('Success'),
                    'message': _('Score: %.1f | Action: %s') % (
                        result.get('score', 0),
                        result.get('action', 'Manual review')),
                    'type': 'success',
                }
            }

        except Exception as e:
            _logger.error(f"Analysis failed: {e}")
            raise UserError(_("Analysis failed: %s") % str(e))

