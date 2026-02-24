import json
import logging
import os
import re
from typing import Dict, Any
from odoo import models, fields, api, _
from odoo.exceptions import UserError, ValidationError
from dotenv import load_dotenv

load_dotenv()

_logger = logging.getLogger(__name__)


class AIQuest(models.Model):
    _inherit = "ai.quest"

    def get_pdf_text(self, session) -> dict:
        """Extract PDF text content from session"""
        session_pdf_attachment = self.env['ir.attachment'].search([
            ('res_model', '=', 'ai.quest.session'),
            ('res_id', '=', session.id),
            ('mimetype', '=', 'application/pdf'),
        ], limit=1)

        if session_pdf_attachment:
            pdf_content = session_pdf_attachment.get_pdf_content()
            return pdf_content
        else:
            return False

    def testfunc(self, name, result):
        """Create new Lead from AI result"""
        try:
            _logger.info(f"Processing testfunc for: {name}")

            if not result:
                raise ValidationError(_("Result is empty"))

            ai_content = None

            if isinstance(result, dict) and 'messages' in result:
                messages = result['messages']
                if messages and len(messages) > 0:
                    last_message = messages[-1]
                    if hasattr(last_message, 'content'):
                        ai_content = last_message.content
                    elif isinstance(last_message, dict) and 'content' in last_message:
                        ai_content = last_message['content']
            elif hasattr(result, 'content'):
                ai_content = result.content

            if not ai_content:
                raise ValidationError(_("Could not extract AI content from result"))

            _logger.info(f"Raw AI Content: {ai_content}")

            ai_result = self._extract_json_from_text(ai_content)

            relevant = bool(ai_result.get('relevant', False))
            category = str(ai_result.get('category', '')).lower()
            score = float(ai_result.get('score', 0.0)) * 100
            reason = str(ai_result.get('reason', ''))

            if not relevant:
                category = "spam"

            if score >= 0.8 and category == "sales":
                action = "Forward to sales"
            elif score >= 0.6 and category == "support":
                action = "Create support ticket"
            elif category == "spam":
                action = "Ignore"
            else:
                action = "Manual review"

            lead_data = {
                'name': name or 'Unnamed Lead',
                'description': ai_content,
                'relevant': relevant,
                'ai_category': category,
                'score': score,
                'reason': reason,
                'action': action,
            }

            lead = self.env['crm.lead'].create(lead_data)
            _logger.info(f"Lead created successfully: {lead.name} (ID: {lead.id})")

            return {
                'success': True,
                'lead_id': lead.id,
                'lead_name': lead.name,
                'message': _('Lead created successfully')
            }

        except ValidationError as e:
            _logger.error(f"Validation error: {e}")
            raise
        except Exception as e:
            _logger.error(f"Unexpected error in testfunc: {e}", exc_info=True)
            raise UserError(_("Failed to create lead: %s") % str(e))

    def _extract_json_from_text(self, text: str) -> dict:
        """Extract JSON object from text intelligently"""
        try:
            try:
                return json.loads(text.strip())
            except json.JSONDecodeError:
                pass

            text_cleaned = text.strip()
            if text_cleaned.startswith('```json'):
                text_cleaned = text_cleaned[7:]
            if text_cleaned.startswith('```'):
                text_cleaned = text_cleaned[3:]
            if text_cleaned.endswith('```'):
                text_cleaned = text_cleaned[:-3]

            try:
                return json.loads(text_cleaned.strip())
            except json.JSONDecodeError:
                pass

            first_brace = text.find('{')
            last_brace = text.rfind('}')

            if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
                json_text = text[first_brace:last_brace + 1]
                try:
                    result = json.loads(json_text)
                    _logger.info(f"Successfully extracted JSON: {result}")
                    return result
                except json.JSONDecodeError as e:
                    _logger.error(f"JSON parse error: {e}")
                    _logger.error(f"Attempted to parse: {json_text}")

            _logger.error(f"Could not extract JSON from: {text}")
            raise ValidationError(_("Could not extract valid JSON from AI response"))

        except Exception as e:
            _logger.error(f"Error in _extract_json_from_text: {e}")
            raise

    def analyze_lead(self, lead_data: Dict[str, Any]) -> Dict[str, Any]:
        """Analyze Lead data and return AI result"""
        try:
            _logger.info(f"Starting AI analysis for lead: {lead_data.get('name')}")

            prompt = self._build_analysis_prompt(lead_data)
            ai_result = self._call_ai_service(prompt)
            parsed_result = self._parse_ai_response(ai_result)

            return parsed_result

        except Exception as e:
            _logger.error(f"Error analyzing lead: {e}", exc_info=True)
            raise ValidationError(_("Failed to analyze lead: %s") % str(e))

    def _build_analysis_prompt(self, lead_data: Dict[str, Any]) -> str:
        """Build AI analysis prompt"""
        prompt = f"""Analyze the following lead and provide a structured assessment.

Lead Information:
- Name: {lead_data.get('name', 'N/A')}
- Email: {lead_data.get('email_from', 'N/A')}
- Phone: {lead_data.get('phone', 'N/A')}
- Partner: {lead_data.get('partner_name', 'N/A')}
- Description: {lead_data.get('description', 'N/A')}

Please analyze this lead and determine:
1. Is this a relevant/qualified lead? (true/false)
2. What category does this lead belong to?
3. What is the quality score? (0-100)
4. What is the reason for your assessment?

IMPORTANT: Respond with ONLY a valid JSON object:
{{
    "relevant": true,
    "category": "High Priority",
    "score": 85.5,
    "reason": "Brief explanation"
}}"""

        return prompt

    def _call_ai_service(self, prompt: str) -> dict:
        """Call Claude AI service"""
        try:
            from langchain_anthropic import ChatAnthropic
            from langchain_core.messages import HumanMessage

            api_key = os.getenv('ANTHROPIC_API_KEY')

            if not api_key:
                raise ValidationError(_("ANTHROPIC_API_KEY not found in .env file"))

            llm = ChatAnthropic(
                model="claude-3-haiku-20240307",
                api_key=api_key,
                temperature=0.3
            )

            response = llm.invoke([HumanMessage(content=prompt)])

            return {'messages': [response]}

        except ImportError:
            raise ValidationError(_("Please install: pip install langchain-anthropic"))
        except Exception as e:
            _logger.error(f"Claude API error: {e}")
            raise ValidationError(_("AI service failed: %s") % str(e))

    def _parse_ai_response(self, ai_result: dict) -> Dict[str, Any]:
        """Parse AI response"""
        try:
            if not ai_result or 'messages' not in ai_result:
                raise ValidationError(_("Invalid AI response"))

            ai_content = ai_result['messages'][-1].content.strip()

            parsed_data = self._extract_json_from_text(ai_content)

            return {
                'relevant': bool(parsed_data.get('relevant', False)),
                'category': str(parsed_data.get('category', 'Uncategorized')),
                'score': float(parsed_data.get('score', 0.0)),
                'reason': str(parsed_data.get('reason', '')),
            }

        except Exception as e:
            _logger.error(f"Parse error: {e}")
            raise ValidationError(_("Failed to parse AI response"))
