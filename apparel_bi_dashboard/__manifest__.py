{
    "name": "Apparel BI Dashboard (Power BI Theme)",
    "summary": "Power BI visual theme for Odoo Spreadsheet Dashboards plus an Apparel Executive BI dashboard",
    "author": "Techneith POC",
    "version": "19.0.1.0.0",
    "category": "Productivity/Dashboard",
    "license": "LGPL-3",
    "depends": [
        "spreadsheet_dashboard",
        "spreadsheet_dashboard_edition",
        "spreadsheet_dashboard_sale",
    ],
    "data": [
        "data/apparel_bi_dashboard_data.xml",
    ],
    "assets": {
        "web.assets_backend": [
            "apparel_bi_dashboard/static/src/scss/powerbi_dashboard.scss",
        ],
    },
    "installable": True,
    "application": False,
}
