{
    "name": "Purchase Garment Matrix",
    "summary": "A compact, style-by-size view of purchase order lines",
    "author": "Techneith POC",
    "version": "19.0.1.0.0",
    "category": "Purchases",
    "license": "LGPL-3",
    "depends": ["purchase_product_matrix"],
    "data": [
        "security/ir.model.access.csv",
        "data/garment_status_tag_data.xml",
        "views/garment_status_tag_views.xml",
        "views/product_views.xml",
        "views/purchase_order_views.xml",
        "report/purchase_garment_report_templates.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "purchase_garment_matrix/static/src/scss/garment_matrix.scss",
            "purchase_garment_matrix/static/src/components/garment_matrix_field.js",
            "purchase_garment_matrix/static/src/components/garment_matrix_field.xml",
        ],
    },
    "installable": True,
    "application": False,
}
