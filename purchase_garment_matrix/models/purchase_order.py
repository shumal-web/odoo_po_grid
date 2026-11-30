from collections import defaultdict
import json

from markupsafe import Markup, escape

from odoo import Command, api, fields, models, _
from odoo.tools.misc import format_amount


class PurchaseOrder(models.Model):
    _inherit = "purchase.order"

    garment_matrix_html = fields.Html(
        string="Garment Matrix",
        compute="_compute_garment_matrix_html",
        sanitize=False,
    )
    garment_matrix_data = fields.Text(
        string="Garment Matrix Data",
        compute="_compute_garment_matrix_data",
        readonly=False,
    )
    garment_matrix_action = fields.Char(
        string="Garment Matrix Action",
        store=False,
    )

    @api.depends(
        "order_line.display_type",
        "order_line.product_id",
        "order_line.product_qty",
        "order_line.price_unit",
        "order_line.price_subtotal",
        "currency_id",
    )
    def _compute_garment_matrix_html(self):
        for order in self:
            order.garment_matrix_html = order._render_garment_matrix_html()

    @api.depends(
        "order_line.display_type",
        "order_line.product_id",
        "order_line.product_qty",
        "order_line.price_unit",
        "order_line.price_subtotal",
        "order_line.garment_status_id",
        "order_line.garment_status_date",
        "currency_id",
        "state",
    )
    def _compute_garment_matrix_data(self):
        for order in self:
            order.garment_matrix_data = json.dumps(order._build_garment_matrix_payload())

    @api.onchange("garment_matrix_action")
    def _onchange_garment_matrix_action(self):
        if not self.garment_matrix_action:
            return
        try:
            payload = json.loads(self.garment_matrix_action)
        except (TypeError, ValueError):
            self.garment_matrix_action = False
            return
        self.garment_matrix_action = False

        action_type = payload.get("type")
        if action_type == "set_qty":
            self._gm_action_set_qty(payload)
        elif action_type == "set_price":
            self._gm_action_set_price(payload)
        elif action_type == "set_status":
            self._gm_action_set_status(payload)
        elif action_type == "set_status_date":
            self._gm_action_set_status_date(payload)
        elif action_type == "remove_row":
            self._gm_action_remove_row(payload)
        elif action_type == "add_product":
            self._gm_action_add_product(payload)
        elif action_type == "set_other_qty":
            self._gm_action_set_other_qty(payload)
        elif action_type == "set_other_price":
            self._gm_action_set_other_price(payload)
        elif action_type == "set_other_status":
            self._gm_action_set_other_status(payload)
        elif action_type == "set_other_status_date":
            self._gm_action_set_other_status_date(payload)
        elif action_type == "remove_other_line":
            self._gm_action_remove_other_line(payload)

        self._compute_garment_matrix_data()

    def _gm_action_set_qty(self, payload):
        template = self.env["product.template"].browse(payload.get("template_id"))
        if not template.exists():
            return
        other_ptav_ids = payload.get("other_ptav_ids") or []
        size_pav_id = payload.get("size_pav_id")
        qty = max(0.0, float(payload.get("qty") or 0.0))

        size_ptav = template.attribute_line_ids.mapped("product_template_value_ids").filtered(
            lambda ptav: ptav.product_attribute_value_id.id == size_pav_id
        )[:1]
        if not size_ptav:
            return

        combination = size_ptav | self.env["product.template.attribute.value"].browse(other_ptav_ids)
        product = template._create_product_variant(combination)
        if not product:
            return

        matching_lines = self.order_line.filtered(
            lambda line: not line.display_type and (line._origin or line).product_id == product
        )
        if qty <= 0:
            if matching_lines:
                if self.state in ("draft", "sent"):
                    self.order_line -= matching_lines
                else:
                    matching_lines.write({"product_qty": 0.0})
            return

        if matching_lines:
            matching_lines[0].product_qty = qty
            if len(matching_lines) > 1 and self.state in ("draft", "sent"):
                self.order_line -= matching_lines[1:]
        else:
            OrderLine = self.env["purchase.order.line"]
            default_vals = OrderLine.default_get(OrderLine._fields.keys())
            last_sequence = self.order_line[-1:].sequence
            if last_sequence:
                default_vals["sequence"] = last_sequence
            self.update(
                {
                    "order_line": [
                        Command.create(
                            dict(
                                default_vals,
                                product_id=product.id,
                                product_qty=qty,
                                product_uom_id=product.uom_id.id,
                            )
                        )
                    ]
                }
            )
            for line in self.order_line.filtered(lambda l: l.product_id == product):
                line._product_id_change()
                line.product_qty = qty

    def _gm_matching_group_lines(self, template_id, other_ptav_ids):
        other_set = set(other_ptav_ids or [])
        lines = self.order_line.filtered(
            lambda line: not line.display_type and line.product_id.product_tmpl_id.id == template_id
        )
        size_attribute = self._detect_size_attribute(lines)
        return lines.filtered(
            lambda line: set(
                line.product_template_attribute_value_ids.filtered(
                    lambda v: v.attribute_id != size_attribute
                ).ids
            )
            == other_set
        )

    def _gm_action_set_price(self, payload):
        price = float(payload.get("price") or 0.0)
        lines = self._gm_matching_group_lines(
            payload.get("template_id"),
            payload.get("other_ptav_ids") or [],
        )
        if lines:
            lines.write({"price_unit": price})

    def _gm_action_set_status(self, payload):
        status_id = payload.get("status_id") or False
        lines = self._gm_matching_group_lines(
            payload.get("template_id"),
            payload.get("other_ptav_ids") or [],
        )
        if lines:
            status_date = fields.Date.context_today(self) if status_id else False
            lines.write(
                {
                    "garment_status_id": int(status_id) if status_id else False,
                    "garment_status_date": status_date,
                }
            )

    def _gm_action_set_status_date(self, payload):
        status_date = payload.get("status_date") or False
        lines = self._gm_matching_group_lines(
            payload.get("template_id"),
            payload.get("other_ptav_ids") or [],
        )
        if lines:
            lines.write({"garment_status_date": status_date})

    def _gm_action_remove_row(self, payload):
        lines = self._gm_matching_group_lines(
            payload.get("template_id"),
            payload.get("other_ptav_ids") or [],
        )
        if lines:
            self.order_line -= lines

    def _gm_action_add_product(self, payload):
        product = self.env["product.product"].browse(payload.get("product_id"))
        if not product.exists():
            return
        OrderLine = self.env["purchase.order.line"]
        default_vals = OrderLine.default_get(OrderLine._fields.keys())
        last_sequence = self.order_line[-1:].sequence
        if last_sequence:
            default_vals["sequence"] = last_sequence
        self.update(
            {
                "order_line": [
                    Command.create(
                        dict(
                            default_vals,
                            product_id=product.id,
                            product_qty=float(payload.get("qty") or 1.0),
                            product_uom_id=product.uom_id.id,
                        )
                    )
                ]
            }
        )
        for line in self.order_line.filtered(lambda l: l.product_id == product)[-1:]:
            line._product_id_change()

    def _gm_find_other_line(self, line_index):
        non_display = self.order_line.filtered(lambda l: not l.display_type and l.product_id)
        if isinstance(line_index, int) and 0 <= line_index < len(non_display):
            return non_display[line_index]
        return self.env["purchase.order.line"]

    def _gm_action_set_other_qty(self, payload):
        line = self._gm_find_other_line(payload.get("line_index"))
        if line:
            qty = max(0.0, float(payload.get("qty") or 0.0))
            if qty <= 0 and self.state in ("draft", "sent"):
                self.order_line -= line
            else:
                line.product_qty = qty

    def _gm_action_set_other_price(self, payload):
        line = self._gm_find_other_line(payload.get("line_index"))
        if line:
            line.price_unit = float(payload.get("price") or 0.0)

    def _gm_action_set_other_status(self, payload):
        line = self._gm_find_other_line(payload.get("line_index"))
        if line:
            status_id = payload.get("status_id") or False
            line.garment_status_id = int(status_id) if status_id else False
            line.garment_status_date = fields.Date.context_today(self) if status_id else False

    def _gm_action_set_other_status_date(self, payload):
        line = self._gm_find_other_line(payload.get("line_index"))
        if line:
            line.garment_status_date = payload.get("status_date") or False

    def _gm_action_remove_other_line(self, payload):
        line = self._gm_find_other_line(payload.get("line_index"))
        if line:
            self.order_line -= line

    @api.model
    def get_garment_template_preview(self, template_id, partner_id=False, currency_id=False):
        """Return size matrix metadata for a selected product.template so it can be edited inline."""
        template = self.env["product.template"].browse(template_id)
        if not template.exists():
            return {"is_matrix": False}

        # Find a size-like attribute (or multi-value attribute) on the template
        attr_lines = template.attribute_line_ids.filtered(lambda al: len(al.value_ids) > 1)
        if not attr_lines:
            variant = template.product_variant_id
            return {
                "is_matrix": False,
                "product_id": variant.id if variant else False,
            }

        size_line = max(
            attr_lines,
            key=lambda al: ("size" in al.attribute_id.name.lower(), len(al.value_ids)),
        )
        size_pavs = [
            {"id": pav.id, "name": pav.name, "sequence": pav.sequence}
            for pav in size_line.value_ids.sorted(lambda v: (v.sequence, v.name))
        ]

        # Other single-value attributes (if any)
        other_ptavs = (template.attribute_line_ids - size_line).mapped("product_template_value_ids")
        # If there are multiple non-size attributes with >1 value, pick first combination for preview
        # or group by first value per attribute line
        other_ptav_ids = []
        color_parts = []
        for al in (template.attribute_line_ids - size_line):
            ptav = al.product_template_value_ids[:1]
            if ptav:
                other_ptav_ids.append(ptav.id)
                color_parts.append(ptav.name)

        name_style, separator, name_description = template.name.partition(" - ")
        style = template.default_code or (name_style if separator else template.name)
        color = ", ".join(color_parts) or (name_description if separator else template.name)

        price = template.standard_price
        if partner_id:
            seller = template.seller_ids.filtered(lambda s: s.partner_id.id == partner_id)[:1]
            if seller:
                price = seller.price

        currency = self.env["res.currency"].browse(currency_id) if currency_id else self.env.company.currency_id
        return {
            "is_matrix": True,
            "template_id": template.id,
            "style": style,
            "color": color,
            "other_ptav_ids": other_ptav_ids,
            "size_pavs": size_pavs,
            "price": price,
            "price_formatted": format_amount(self.env, price, currency),
        }

    def _detect_size_attribute(self, template_lines):
        attributes = defaultdict(lambda: self.env["product.template.attribute.value"])
        for line in template_lines:
            for value in line.product_template_attribute_value_ids:
                attributes[value.attribute_id] |= value

        varying_attributes = {
            attribute: values
            for attribute, values in attributes.items()
            if len(values.product_attribute_value_id) > 1
        }
        if not varying_attributes:
            return self.env["product.attribute"]
        return max(
            varying_attributes,
            key=lambda attribute: (
                "size" in attribute.name.lower(),
                len(varying_attributes[attribute]),
            ),
        )

    def _build_garment_matrix_payload(self):
        self.ensure_one()
        all_lines = self.order_line.filtered(lambda line: not line.display_type and line.product_id)
        line_index_map = {line: idx for idx, line in enumerate(all_lines)}

        rows, columns, other_lines = self._get_garment_matrix_rows(all_lines)
        json_rows = []
        for row in rows:
            template = self.env["product.template"].browse(row["template_id"])
            template_size_pav_ids = set(
                template.attribute_line_ids.mapped("value_ids").ids
            )
            cells = {}
            for value_id, _name in columns:
                cells[str(value_id)] = {
                    "qty": row["quantities"].get(value_id, 0.0),
                    "available": value_id in template_size_pav_ids,
                }
            json_rows.append(
                {
                    "key": f"{row['template_id']}:{','.join(map(str, row['other_ptav_ids']))}",
                    "template_id": row["template_id"],
                    "other_ptav_ids": row["other_ptav_ids"],
                    "style": row["style"],
                    "color": row["color"],
                    "cells": cells,
                    "total": row["total"],
                    "price": row["price"],
                    "price_formatted": (
                        format_amount(self.env, row["price"], self.currency_id)
                        if row["price"] is not None
                        else _("Mixed")
                    ),
                    "amount": row["amount"],
                    "amount_formatted": format_amount(self.env, row["amount"], self.currency_id),
                    "status_id": row["status_id"],
                    "status_name": row["status_name"],
                    "status_color": row["status_color"],
                    "status_date": row["status_date"],
                }
            )

        json_other = []
        for line in other_lines.sorted(lambda item: (item.sequence, item.id)):
            json_other.append(
                {
                    "line_index": line_index_map.get(line, -1),
                    "product_id": line.product_id.id,
                    "default_code": line.product_id.default_code or "—",
                    "display_name": line.product_id.display_name,
                    "qty": line.product_qty,
                    "price_unit": line.price_unit,
                    "price_formatted": format_amount(self.env, line.price_unit, self.currency_id),
                    "amount": line.price_subtotal,
                    "amount_formatted": format_amount(self.env, line.price_subtotal, self.currency_id),
                    "status_id": line.garment_status_id.id or False,
                    "status_name": line.garment_status_id.name or "",
                    "status_color": line.garment_status_id.color or 0,
                    "status_date": line.garment_status_date.isoformat() if line.garment_status_date else "",
                }
            )

        status_tags = [
            {"id": tag.id, "name": tag.name, "color": tag.color}
            for tag in self.env["garment.status.tag"].search([])
        ]

        return {
            "editable": self.state in ("draft", "sent", "to approve"),
            "columns": [{"id": vid, "name": name} for vid, name in columns],
            "rows": json_rows,
            "other_lines": json_other,
            "status_tags": status_tags,
        }

    def _get_garment_matrix_report_data(self):
        """Return grouped matrix data for RFQ and PO QWeb PDF reports."""
        self.ensure_one()
        return self._build_garment_matrix_payload()

    def _render_garment_matrix_html(self):
        self.ensure_one()
        lines = self.order_line.filtered(lambda line: not line.display_type and line.product_id)
        if not lines:
            return Markup(
                '<div class="o_garment_matrix_empty">'
                '<span class="fa fa-table" aria-hidden="true"></span>'
                '<div><strong>%s</strong><p>%s</p></div>'
                "</div>"
            ) % (
                escape(_("No products to group yet")),
                escape(_("Add variants in the Products tab and they will appear here automatically.")),
            )

        matrix_rows, size_columns, other_lines = self._get_garment_matrix_rows(lines)
        sections = [
            Markup(
                '<div class="o_garment_matrix_intro">'
                '<div><strong>%s</strong><span>%s</span></div>'
                '<div class="o_garment_matrix_count">%s</div>'
                "</div>"
            ) % (
                escape(_("Style / size summary")),
                escape(_("Live view of the purchase lines. Edit quantities from Products or Add a product matrix.")),
                escape(_("%s grouped styles", len(matrix_rows))),
            )
        ]

        if matrix_rows:
            sections.append(self._render_variant_table(matrix_rows, size_columns))
        if other_lines:
            sections.append(self._render_other_items_table(other_lines))
        return Markup('<div class="o_garment_matrix_sheet">%s</div>') % Markup("").join(sections)

    def _get_garment_matrix_rows(self, lines):
        """Group multi-variant templates, leaving ordinary items in a smaller table."""
        by_template = defaultdict(lambda: self.env["purchase.order.line"])
        for line in lines:
            by_template[line.product_id.product_tmpl_id] |= line

        rows = []
        column_meta = {}
        other_lines = self.env["purchase.order.line"]

        for template, template_lines in by_template.items():
            attributes = defaultdict(lambda: self.env["product.template.attribute.value"])
            for line in template_lines:
                for value in line.product_template_attribute_value_ids:
                    attributes[value.attribute_id] |= value

            varying_attributes = {
                attribute: values
                for attribute, values in attributes.items()
                if len(values.product_attribute_value_id) > 1
            }
            if not varying_attributes or len(template_lines) < 2:
                other_lines |= template_lines
                continue

            size_attribute = max(
                varying_attributes,
                key=lambda attribute: (
                    "size" in attribute.name.lower(),
                    len(varying_attributes[attribute]),
                ),
            )
            # Include all defined size values on the template so 0-qty sizes are also editable
            template_size_line = template.attribute_line_ids.filtered(
                lambda al: al.attribute_id == size_attribute
            )[:1]
            if template_size_line:
                for pav in template_size_line.value_ids:
                    column_meta[pav.id] = (pav.sequence, pav.name)
            else:
                for value in varying_attributes[size_attribute]:
                    pav = value.product_attribute_value_id
                    column_meta[pav.id] = (pav.sequence, pav.name)

            grouped = defaultdict(lambda: self.env["purchase.order.line"])
            for line in template_lines:
                other_values = line.product_template_attribute_value_ids.filtered(
                    lambda value: value.attribute_id != size_attribute
                )
                grouped[tuple(sorted(other_values.ids))] |= line

            for other_value_ids, grouped_lines in grouped.items():
                quantities = defaultdict(float)
                for line in grouped_lines:
                    size_value = line.product_template_attribute_value_ids.filtered(
                        lambda value: value.attribute_id == size_attribute
                    )[:1]
                    if size_value:
                        quantities[size_value.product_attribute_value_id.id] += line.product_qty

                other_values = self.env["product.template.attribute.value"].browse(other_value_ids)
                name_style, separator, name_description = template.name.partition(" - ")
                style = template.default_code or (name_style if separator else template.name)
                color = ", ".join(other_values.mapped("name"))
                if not color and separator:
                    color = name_description
                color = color or template.name
                prices = grouped_lines.mapped("price_unit")
                common_price = prices[0] if prices and all(price == prices[0] for price in prices) else None
                status_ids = grouped_lines.mapped("garment_status_id")
                status = status_ids[0] if len(status_ids) == 1 else self.env["garment.status.tag"]
                status_dates = [d for d in grouped_lines.mapped("garment_status_date") if d]
                status_date = max(status_dates).isoformat() if status_dates else ""
                rows.append(
                    {
                        "template_id": template.id,
                        "other_ptav_ids": list(other_value_ids),
                        "style": style,
                        "color": color,
                        "quantities": quantities,
                        "total": sum(grouped_lines.mapped("product_qty")),
                        "price": common_price,
                        "amount": sum(grouped_lines.mapped("price_subtotal")),
                        "status_id": status.id or False,
                        "status_name": status.name or "",
                        "status_color": status.color or 0,
                        "status_date": status_date,
                    }
                )

        columns = [
            (value_id, name)
            for value_id, (_sequence, name) in sorted(
                column_meta.items(), key=lambda item: (item[1][0], item[1][1])
            )
        ]
        rows.sort(key=lambda row: (row["style"], row["color"]))
        return rows, columns, other_lines

    def _render_variant_table(self, rows, columns):
        header_cells = [
            Markup('<th class="o_gm_style">%s</th>') % escape(_("Style")),
            Markup('<th class="o_gm_color">%s</th>') % escape(_("Color / Description")),
        ]
        header_cells.extend(
            Markup('<th class="o_gm_size">%s</th>') % escape(name)
            for _value_id, name in columns
        )
        header_cells.extend(
            [
                Markup('<th class="o_gm_total">%s</th>') % escape(_("Total")),
                Markup('<th class="o_gm_money">%s</th>') % escape(_("Price")),
                Markup('<th class="o_gm_money">%s</th>') % escape(_("Amount")),
            ]
        )

        body_rows = []
        for row in rows:
            cells = [
                Markup('<td class="o_gm_style"><strong>%s</strong></td>') % escape(row["style"]),
                Markup('<td class="o_gm_color">%s</td>') % escape(row["color"]),
            ]
            cells.extend(
                Markup('<td class="o_gm_qty%s">%s</td>')
                % (
                    " o_gm_zero" if not row["quantities"].get(value_id) else "",
                    escape(self._format_garment_qty(row["quantities"].get(value_id, 0))),
                )
                for value_id, _name in columns
            )
            cells.extend(
                [
                    Markup('<td class="o_gm_total"><strong>%s</strong></td>')
                    % escape(self._format_garment_qty(row["total"])),
                    Markup('<td class="o_gm_money">%s</td>')
                    % escape(
                        format_amount(self.env, row["price"], self.currency_id)
                        if row["price"] is not None
                        else _("Mixed")
                    ),
                    Markup('<td class="o_gm_money o_gm_amount"><strong>%s</strong></td>')
                    % escape(format_amount(self.env, row["amount"], self.currency_id)),
                ]
            )
            body_rows.append(Markup("<tr>%s</tr>") % Markup("").join(cells))

        return Markup(
            '<div class="o_garment_matrix_scroll">'
            '<table class="o_garment_matrix_table">'
            "<thead><tr>%s</tr></thead><tbody>%s</tbody>"
            "</table></div>"
        ) % (Markup("").join(header_cells), Markup("").join(body_rows))

    def _render_other_items_table(self, lines):
        rows = []
        for line in lines.sorted(lambda item: (item.sequence, item.id)):
            rows.append(
                Markup(
                    "<tr><td>%s</td><td>%s</td>"
                    '<td class="o_gm_qty">%s</td><td class="o_gm_money">%s</td>'
                    '<td class="o_gm_money o_gm_amount">%s</td></tr>'
                )
                % (
                    escape(line.product_id.default_code or "—"),
                    escape(line.product_id.display_name),
                    escape(self._format_garment_qty(line.product_qty)),
                    escape(format_amount(self.env, line.price_unit, self.currency_id)),
                    escape(format_amount(self.env, line.price_subtotal, self.currency_id)),
                )
            )
        return Markup(
            '<section class="o_garment_matrix_other"><h4>%s</h4>'
            '<div class="o_garment_matrix_scroll"><table class="o_garment_matrix_table">'
            "<thead><tr><th>%s</th><th>%s</th><th>%s</th><th>%s</th><th>%s</th></tr></thead>"
            "<tbody>%s</tbody></table></div></section>"
        ) % (
            escape(_("Other purchase items")),
            escape(_("Reference")),
            escape(_("Product")),
            escape(_("Quantity")),
            escape(_("Price")),
            escape(_("Amount")),
            Markup("").join(rows),
        )

    @staticmethod
    def _format_garment_qty(quantity):
        return f"{quantity:g}"


class PurchaseOrderLine(models.Model):
    _inherit = "purchase.order.line"

    garment_status_id = fields.Many2one(
        "garment.status.tag",
        string="Status",
    )
    garment_status_date = fields.Date(
        string="Status Date",
    )

    @api.onchange("garment_status_id")
    def _onchange_garment_status_id(self):
        for line in self:
            line.garment_status_date = (
                fields.Date.context_today(line) if line.garment_status_id else False
            )

    @api.model_create_multi
    def create(self, vals_list):
        today = fields.Date.context_today(self)
        for vals in vals_list:
            if vals.get("garment_status_id") and not vals.get("garment_status_date"):
                vals["garment_status_date"] = today
        return super().create(vals_list)

    def write(self, vals):
        if "garment_status_id" in vals and "garment_status_date" not in vals:
            vals = dict(vals)
            vals["garment_status_date"] = (
                fields.Date.context_today(self) if vals["garment_status_id"] else False
            )
        return super().write(vals)
