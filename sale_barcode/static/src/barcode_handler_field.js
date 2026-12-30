import { registry } from "@web/core/registry";
import { standardFieldProps } from "@web/views/fields/standard_field_props";
import { useBus, useService } from "@web/core/utils/hooks";
import { Component, useProps, xml } from "@odoo/owl";

/**
 * Feeds every scan into the field it is bound to, so that its onchange runs on
 * the record being edited. Replaces the barcode_handler widget that 20.0
 * removed together with barcodes.barcode_events_mixin.
 */
export class SaleBarcodeHandlerField extends Component {
    static template = xml``;
    props = useProps(standardFieldProps);

    setup() {
        const barcode = useService("barcode");
        useBus(barcode.bus, "barcode_scanned", this.onBarcodeScanned.bind(this));
    }

    onBarcodeScanned(event) {
        const { barcode } = event.detail;
        this.props.record.update({ [this.props.name]: barcode });
    }
}

export const saleBarcodeHandlerField = {
    component: SaleBarcodeHandlerField,
    supportedTypes: ["char"],
};

registry.category("fields").add("sale_barcode_handler", saleBarcodeHandlerField);
