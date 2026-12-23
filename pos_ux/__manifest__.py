{
    "name": "Point of Sale UX",
<<<<<<< ac18551383d2fa33a3727fd10807d7bb10ea3639
    "version": "20.0.1.1.0",
||||||| 28658a7511526bbd0369c543c5af7e37e302e1f6
    "version": "19.0.1.4.1",
=======
    "version": "19.0.1.5.0",
>>>>>>> dbe56f288684d39cd73c121fa3858351d988ab32
    "category": "Point of Sale",
    "author": "ADHOC SA",
    "depends": [
        "point_of_sale",
    ],
    "data": [
        "data/ir_cron.xml",
        "views/pos_session_view.xml",
        "views/res_config_settings_view.xml",
    ],
    "assets": {
        "point_of_sale._assets_pos": [
            "pos_ux/static/src/**/*",
        ],
    },
    "installable": True,
    "auto_install": True,
    "license": "LGPL-3",
}
