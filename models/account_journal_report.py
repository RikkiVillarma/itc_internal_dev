from odoo import models
from odoo.osv import expression


class JournalReportCustomHandler(models.AbstractModel):
    _inherit = 'account.journal.report.handler'

    def journal_report_action_dropdown_audit_default_tax_report(self, options, params):
        """Audit every tax represented by a grouped summary row.

        The standard action receives one ``account.tax`` line id.  For a
        grouped row, that id is only the first representative tax, so expand
        it to all taxes sharing the same VAT category.
        """
        report = self.env['account.report'].browse(options['report_id'])
        model, tax_id = report._get_model_info_from_id(params['line_id'])
        tax = self.env['account.tax'].browse(tax_id) if model == 'account.tax' else self.env['account.tax']

        if not tax:
            return self.env['account.generic.tax.report.handler'].caret_option_audit_tax(options, params)

        category_taxes = self.env['account.tax'].search([
            ('x_vat_category', '=', tax.x_vat_category),
        ])
        domain = report._get_options_domain(options, 'strict_range') + expression.OR((
            [
                ('tax_ids', 'in', category_taxes.ids),
                ('tax_repartition_line_id', '=', False),
            ],
            [
                ('tax_line_id', 'in', category_taxes.ids),
            ],
            [
                ('tax_ids', 'in', category_taxes.ids),
                ('tax_repartition_line_id', '!=', False),
            ],
        ))

        return {
            'type': 'ir.actions.act_window',
            'name': 'Journal Items for Tax Audit',
            'res_model': 'account.move.line',
            'views': [[self.env.ref('account.view_move_line_tax_audit_tree').id, 'list']],
            'domain': domain,
            'context': {**self.env.context, 'search_default_group_by_account': 2, 'expand': 1},
        }

    def _get_generic_tax_summary_for_sections(self, options, data):
        """Group the global journal tax summary by the BIR VAT category.

        Journal-level summaries remain grouped by individual tax. Taxes without
        a VAT category are grouped together as withholding taxes.
        """
        result = super()._get_generic_tax_summary_for_sections(options, data)

        # ``data`` is empty of journal selectors only for the global summary.
        if data.get('journal_id') or data.get('journal_type'):
            return result

        report = self.env['account.report'].browse(options['report_id'])
        tax_field = self.env['account.tax']._fields.get('x_vat_category')
        if not tax_field:
            return result

        category_labels = dict(tax_field.selection)

        # Read the source columns again.  Depending on the report mode, the
        # rows returned by the journal summary can omit some *_no_format keys
        # (notably base_amount and tax_amount), even though the generic tax
        # report has the values in its columns.
        tax_report_options = self._get_generic_tax_report_options(options, data)
        tax_report_options['account_journal_report_tax_deductibility_columns'] = True
        tax_report = self.env.ref('account.generic_tax_report')
        raw_tax_values = {}
        for tax_report_line in tax_report._get_lines(tax_report_options):
            model, tax_id = report._parse_line_id(tax_report_line.get('id'))[-1][1:]
            if model == 'account.tax':
                raw_tax_values[tax_id] = {
                    field: tax_report_line['columns'][index].get('no_format', 0.0) or 0.0
                    for index, field in enumerate((
                        'base_amount', 'tax_amount', 'tax_non_deductible',
                        'tax_deductible', 'tax_due',
                    ))
                }

        grouped_result = {}

        for country_name, tax_lines in result.items():
            grouped_lines = {}
            for tax_line in tax_lines:
                parsed_line = report._parse_line_id(tax_line.get('line_id'))
                model, tax_id = parsed_line[-1][1:] if parsed_line else (None, None)
                tax = self.env['account.tax'].browse(tax_id) if model == 'account.tax' else self.env['account.tax']
                category = tax.x_vat_category if tax else False
                # Keep non-VAT taxes separate. VAT taxes are merged by category.
               

                # VAT taxes are merged by category. Taxes without a category
                # are grouped together as withholding taxes.
                 #grouping_key = ('category', category) if category else ('tax', tax_line.get('line_id'))
                grouping_key = ('category', category or '__withholding__')
                if grouping_key not in grouped_lines:
                    grouped_lines[grouping_key] = dict(tax_line)
                    # if category:
                    #     grouped_lines[grouping_key]['name'] = category_labels.get(category, category)
                    #     for field in (
                    #         'base_amount', 'tax_amount', 'tax_non_deductible',
                    #         'tax_deductible', 'tax_due',
                    #     ):
                    #         value = raw_tax_values.get(tax.id, {}).get(
                    #             field, tax_line.get(f'{field}_no_format', 0.0),
                    #         ) or 0.0
                    #         grouped_lines[grouping_key][f'{field}_no_format'] = value
                    #         grouped_lines[grouping_key][field] = report._format_value(
                    #             options, value, 'monetary',
                    #         )
                        # Keep a valid tax line id for the existing audit action.
                    grouped_lines[grouping_key]['name'] = (
                        category_labels.get(category, category)
                        if category else 'Withholding Taxes'
                    )
                    for field in (
                        'base_amount', 'tax_amount', 'tax_non_deductible',
                        'tax_deductible', 'tax_due',
                    ):
                        value = raw_tax_values.get(tax.id, {}).get(
                            field, tax_line.get(f'{field}_no_format', 0.0),
                        ) or 0.0
                        grouped_lines[grouping_key][f'{field}_no_format'] = value
                        grouped_lines[grouping_key][field] = report._format_value(
                            options, value, 'monetary',
                        )
                    # Keep a valid tax line id for the existing audit action.
                    continue

                grouped_line = grouped_lines[grouping_key]
                for field in (
                    'base_amount', 'tax_amount', 'tax_non_deductible',
                    'tax_deductible', 'tax_due',
                ):
                    no_format_field = f'{field}_no_format'
                    tax_value = raw_tax_values.get(tax.id, {}).get(
                        field, tax_line.get(no_format_field, 0.0),
                    ) or 0.0
                    grouped_line[no_format_field] = (
                        grouped_line.get(no_format_field, 0.0)
                        + tax_value
                    )
                    grouped_line[field] = report._format_value(
                        options, grouped_line[no_format_field], 'monetary',
                    )

            grouped_result[country_name] = list(grouped_lines.values())

        return grouped_result
