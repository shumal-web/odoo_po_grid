import { Component, useState } from "@odoo/owl";
import { _t } from "@web/core/l10n/translation";
import { registry } from "@web/core/registry";
import { useService } from "@web/core/utils/hooks";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { Many2XAutocomplete } from "@web/views/fields/relational_utils";

export class GarmentMatrixField extends Component {
    static template = "purchase_garment_matrix.GarmentMatrixField";
    static components = { Many2XAutocomplete };
    static props = {
        ...standardFieldProps,
    };

    setup() {
        this.orm = useService("orm");
        this.state = useState({
            addingProduct: false,
            draftRows: [],
            busy: false,
        });
    }

    get matrixData() {
        const raw = this.props.record.data[this.props.name];
        if (!raw) {
            return { editable: true, columns: [], rows: [], other_lines: [] };
        }
        try {
            return JSON.parse(raw);
        } catch {
            return { editable: true, columns: [], rows: [], other_lines: [] };
        }
    }

    get isEditable() {
        return !this.props.readonly && this.matrixData.editable !== false;
    }

    get mergedColumns() {
        const map = new Map();
        for (const col of this.matrixData.columns || []) {
            map.set(col.id, col);
        }
        for (const draft of this.state.draftRows) {
            for (const pav of draft.size_pavs || []) {
                if (!map.has(pav.id)) {
                    map.set(pav.id, { id: pav.id, name: pav.name });
                }
            }
        }
        return Array.from(map.values());
    }

    get allRows() {
        const persisted = this.matrixData.rows || [];
        const persistedKeys = new Set(persisted.map((r) => r.key));
        const activeDrafts = this.state.draftRows.filter((d) => !persistedKeys.has(d.key));
        return [...persisted, ...activeDrafts];
    }

    get otherLines() {
        return this.matrixData.other_lines || [];
    }

    get statusTags() {
        return this.matrixData.status_tags || [];
    }

    getCell(row, colId) {
        return row.cells?.[String(colId)];
    }

    formatQty(qty) {
        if (!qty) {
            return "0";
        }
        return Number.isInteger(qty) ? String(qty) : String(Number(qty.toFixed(2)));
    }

    get activeActions() {
        return { create: false, createEdit: false, write: false };
    }

    getProductDomain() {
        return [["purchase_ok", "=", true]];
    }

    onStartAddProduct() {
        this.state.addingProduct = true;
    }

    onCancelAddProduct() {
        this.state.addingProduct = false;
    }

    async onSelectProduct(selection) {
        const chosen = Array.isArray(selection) ? selection[0] : selection;
        if (!chosen || !chosen.id) {
            this.state.addingProduct = false;
            return;
        }
        this.state.addingProduct = false;
        this.state.busy = true;
        try {
            const partnerId = this.props.record.data.partner_id?.id || false;
            const currencyId = this.props.record.data.currency_id?.id || false;
            const preview = await this.orm.call(
                "purchase.order",
                "get_garment_template_preview",
                [chosen.id, partnerId, currencyId]
            );
            if (!preview.is_matrix) {
                if (preview.product_id) {
                    await this._dispatchAction({
                        type: "add_product",
                        product_id: preview.product_id,
                        qty: 1,
                    });
                }
                return;
            }
            const key = `${preview.template_id}:${(preview.other_ptav_ids || []).join(",")}`;
            const existsInPersisted = (this.matrixData.rows || []).some((r) => r.key === key);
            const existsInDraft = this.state.draftRows.some((r) => r.key === key);
            if (!existsInPersisted && !existsInDraft) {
                const cells = {};
                for (const pav of preview.size_pavs || []) {
                    cells[String(pav.id)] = { qty: 0, available: true };
                }
                this.state.draftRows.push({
                    key,
                    isDraft: true,
                    template_id: preview.template_id,
                    other_ptav_ids: preview.other_ptav_ids || [],
                    style: preview.style,
                    color: preview.color,
                    supplier_color: preview.supplier_color || "",
                    selected_color_ptav_id: preview.selected_color_ptav_id || false,
                    color_options: preview.color_options || [],
                    fabric: preview.fabric || "",
                    size_pavs: preview.size_pavs || [],
                    cells,
                    total: 0,
                    price: preview.price,
                    price_formatted: preview.price_formatted,
                    amount: 0,
                    amount_formatted: "0.00",
                });
            }
        } finally {
            this.state.busy = false;
        }
    }

    async onQtyChange(row, colId, ev) {
        const raw = ev.target.value;
        const parsed = parseFloat(raw);
        const qty = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
        const currentQty = row.cells?.[String(colId)]?.qty || 0;
        if (qty === currentQty) {
            ev.target.value = this.formatQty(currentQty);
            return;
        }
        if (row.isDraft && qty <= 0) {
            ev.target.value = "0";
            return;
        }
        await this._dispatchAction({
            type: "set_qty",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            size_pav_id: colId,
            fabric: row.fabric || "",
            qty,
        });
        if (row.isDraft) {
            this.state.draftRows = this.state.draftRows.filter((d) => d.key !== row.key);
        }
    }

    async onPriceChange(row, ev) {
        const parsed = parseFloat(ev.target.value);
        const price = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
        if (row.isDraft || price === row.price) {
            return;
        }
        await this._dispatchAction({
            type: "set_price",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            price,
        });
    }

    async onFabricChange(row, ev) {
        const fabric = (ev.target.value || "").trim();
        if (row.isDraft) {
            row.fabric = fabric;
            return;
        }
        if (fabric === (row.fabric || "")) {
            return;
        }
        await this._dispatchAction({
            type: "set_fabric",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            fabric,
        });
    }

    async onColorChange(row, ev) {
        const newColorPtavId = ev.target.value ? parseInt(ev.target.value, 10) : false;
        if (!newColorPtavId || newColorPtavId === row.selected_color_ptav_id) {
            return;
        }
        const opt = (row.color_options || []).find((o) => o.ptav_id === newColorPtavId);
        if (row.isDraft) {
            const oldId = row.selected_color_ptav_id;
            const otherIds = (row.other_ptav_ids || []).filter((id) => id !== oldId);
            otherIds.push(newColorPtavId);
            row.other_ptav_ids = otherIds;
            row.selected_color_ptav_id = newColorPtavId;
            if (opt) {
                row.color = opt.name;
                row.supplier_color = opt.supplier_color || "";
            }
            row.key = `${row.template_id}:${otherIds.join(",")}`;
            return;
        }
        await this._dispatchAction({
            type: "set_color",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            new_color_ptav_id: newColorPtavId,
        });
    }

    async onStatusChange(row, ev) {
        if (row.isDraft) {
            return;
        }
        const statusId = ev.target.value ? parseInt(ev.target.value, 10) : false;
        await this._dispatchAction({
            type: "set_status",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            status_id: statusId,
        });
    }

    async onStatusDateChange(row, ev) {
        if (row.isDraft) {
            return;
        }
        await this._dispatchAction({
            type: "set_status_date",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
            status_date: ev.target.value || false,
        });
    }

    async onRemoveRow(row) {
        if (row.isDraft) {
            this.state.draftRows = this.state.draftRows.filter((d) => d.key !== row.key);
            return;
        }
        await this._dispatchAction({
            type: "remove_row",
            template_id: row.template_id,
            other_ptav_ids: row.other_ptav_ids || [],
        });
    }

    async onOtherQtyChange(line, ev) {
        const parsed = parseFloat(ev.target.value);
        const qty = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
        if (qty === line.qty) {
            return;
        }
        await this._dispatchAction({
            type: "set_other_qty",
            line_index: line.line_index,
            qty,
        });
    }

    async onOtherPriceChange(line, ev) {
        const parsed = parseFloat(ev.target.value);
        const price = Number.isFinite(parsed) && parsed >= 0 ? parsed : 0;
        if (price === line.price_unit) {
            return;
        }
        await this._dispatchAction({
            type: "set_other_price",
            line_index: line.line_index,
            price,
        });
    }

    async onOtherStatusChange(line, ev) {
        const statusId = ev.target.value ? parseInt(ev.target.value, 10) : false;
        await this._dispatchAction({
            type: "set_other_status",
            line_index: line.line_index,
            status_id: statusId,
        });
    }

    async onOtherStatusDateChange(line, ev) {
        await this._dispatchAction({
            type: "set_other_status_date",
            line_index: line.line_index,
            status_date: ev.target.value || false,
        });
    }

    async onRemoveOtherLine(line) {
        await this._dispatchAction({
            type: "remove_other_line",
            line_index: line.line_index,
        });
    }

    async _dispatchAction(payload) {
        this.state.busy = true;
        try {
            await this.props.record.update({
                garment_matrix_action: JSON.stringify(payload),
            });
        } finally {
            this.state.busy = false;
        }
    }
}

registry.category("fields").add("garment_matrix", {
    component: GarmentMatrixField,
    displayName: _t("Garment Matrix"),
    supportedTypes: ["text"],
});
