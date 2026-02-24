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


class Tender(models.Model):
    _name = 'tender.tender'
    _description = 'Open Tender (Öppen Upphandling)'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'deadline desc'

    name = fields.Char('Tender Reference', required=True, default='New', tracking=True)
    origin_email = fields.Char('Source Email', tracking=True)
    title = fields.Char('Title', required=True, tracking=True)
    description = fields.Text('Description', tracking=True)
    deadline = fields.Datetime('Bid Deadline', required=True, tracking=True)
    estimated_value = fields.Float('Estimated Value (SEK)')
    currency_id = fields.Many2one('res.currency', default=lambda self: self.env.ref('base.SEK'))
    state = fields.Selection([
        ('draft', 'Draft'),
        ('published', 'Published'),
        ('bids_open', 'Bids Open'),
        ('evaluated', 'Evaluated'),
        ('awarded', 'Awarded'),
        ('closed', 'Closed')
    ], default='draft', tracking=True)
    tender_line_ids = fields.One2many('tender.tenderline', 'tender_id', string='Tender Lines')
    bid_ids = fields.One2many('tender.bid', 'tender_id', string='Bids')
    attachment_ids = fields.Many2many('ir.attachment', string='Attachments')
    company_id = fields.Many2one('res.company', default=lambda self: self.env.company)

    @api.model
    def create(self, vals):
        if vals.get('name', 'New') == 'New':
            vals['name'] = self.env['ir.sequence'].next_by_code('tender.tender') or 'New'
        return super().create(vals)

    def action_publish(self):
        self.state = 'published'

    @api.depends('bid_ids.price_total', 'bid_ids.state')
    def _compute_lowest_bid(self):
        for record in self:
            valid_bids = record.bid_ids.filtered(lambda b: b.state == 'submitted')
            record.lowest_bid_id = valid_bids and min(valid_bids, key=lambda b: b.price_total) or False

    lowest_bid_id = fields.Many2one('tender.bid', compute='_compute_lowest_bid', store=True)


class TenderLine(models.Model):
    _name = 'tender.tenderline'
    _description = 'Tender Line Item'

    tender_id = fields.Many2one('tender.tender', required=True, ondelete='cascade')
    name = fields.Char('Description', required=True)
    product_id = fields.Many2one('product.product', string='Product/Service')
    quantity = fields.Float('Quantity', required=True, default=1.0)
    uom_id = fields.Many2one('uom.uom', string='Unit of Measure', required=True)
    specifications = fields.Text('Technical Specs')


class TenderBid(models.Model):
    _name = 'tender.bid'
    _description = 'Supplier Bid'
    _inherit = ['mail.thread']
    _order = 'price_total asc, create_date desc'

    tender_id = fields.Many2one('tender.tender', required=True, ondelete='cascade')
    supplier_id = fields.Many2one('res.partner', 'Supplier', required=True, tracking=True)
    state = fields.Selection([
        ('draft', 'Draft'),
        ('submitted', 'Submitted'),
        ('evaluated', 'Evaluated'),
        ('accepted', 'Accepted'),
        ('rejected', 'Rejected')
    ], default='draft', tracking=True)
    submission_date = fields.Datetime('Submitted On', default=fields.Datetime.now)
    price_total = fields.Float('Total Price (SEK)', compute='_compute_price_total', store=True)
    bid_line_ids = fields.One2many('tender.bidline', 'bid_id', string='Bid Lines')
    attachment_ids = fields.Many2many('ir.attachment', string='Bid Documents')
    score = fields.Float('Evaluation Score (0-100)', digits=(3, 1))
    comments = fields.Text('Evaluation Comments')

    @api.depends('bid_line_ids.price_subtotal')
    def _compute_price_total(self):
        for bid in self:
            bid.price_total = sum(bid.bid_line_ids.mapped('price_subtotal'))

    def action_submit(self):
        self.state = 'submitted'


class TenderBidLine(models.Model):
    _name = 'tender.bidline'
    _description = 'Bid Line Item'

    bid_id = fields.Many2one('tender.bid', required=True, ondelete='cascade')
    tender_line_id = fields.Many2one('tender.tenderline', required=True)
    price_unit = fields.Float('Unit Price (SEK)')
    quantity = fields.Float('Quantity', related='tender_line_id.quantity', store=True)
    price_subtotal = fields.Float('Subtotal', compute='_compute_subtotal', store=True)

    @api.depends('price_unit', 'quantity')
    def _compute_subtotal(self):
        for line in self:
            line.price_subtotal = line.price_unit * line.quantity


class TenderEmailLog(models.Model):
    _name = 'tender.emaillog'
    _description = 'Tender Email Log'
    _inherit = ['mail.thread']
    _order = 'create_date desc'

    name = fields.Char('Subject', required=True)
    sender = fields.Char('Sender Email')
    body = fields.Html('Email Body')
    tender_id = fields.Many2one('tender.tender', string='Created Tender')
    attachment_ids = fields.Many2many('ir.attachment', string='Attachments')
    parsed_at = fields.Datetime('Parsed At', default=fields.Datetime.now)
    state = fields.Selection([('received', 'Received'), ('parsed', 'Parsed'), ('failed', 'Failed')], 
                           default='received')

    def message_process(self, message, custom_values=None):
        """Override to auto-parse and create tender from email"""
        super().message_process(message, custom_values)
        # Auto-parse logic would go here (email parsing, tender creation)
        # For now, just mark as parsed
        self.state = 'parsed'
