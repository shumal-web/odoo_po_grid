from odoo import fields, models


class ProductAttributeValue(models.Model):
    _inherit = "product.attribute.value"

    supplier_color = fields.Char(
        string="Supplier / Procurement Color",
        help="Technical or Pantone color name sent to suppliers (e.g. IVY GREEN 19-0510 TCX).",
    )


class ProductTemplate(models.Model):
    _inherit = "product.template"

    garment_fabric = fields.Char(
        string="Self Fabric",
        help="Default self-fabric code for garment matrix rows (e.g. DA-SNS1314).",
    )
    fabric_code = fields.Char(string="Fabric Code")
    fabric_content_color = fields.Text(string="Content & Color")
    fabric_weight = fields.Char(string="Weight")
    fabric_width = fields.Char(string="Width")
    fabric_name = fields.Char(string="Fabric")
