from odoo import fields, models


class GarmentStatusTag(models.Model):
    _name = "garment.status.tag"
    _description = "Garment Status Tag"
    _order = "sequence, name, id"

    name = fields.Char(string="Status", required=True, translate=True)
    color = fields.Integer(string="Color Index", default=0)
    sequence = fields.Integer(string="Sequence", default=10)
    active = fields.Boolean(default=True)
