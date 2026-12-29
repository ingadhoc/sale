##############################################################################
# For copyright and license notices, see __manifest__.py file in module root
# directory
##############################################################################
from odoo import models


class BaseExceptionMethod(models.AbstractModel):
    _inherit = "base.exception.method"

    def _get_base_domain(self):
        """Let the ignore button re-evaluate a record that is already ignored.

        The base domain leaves the ignored records out of every detection, so
        without this the rules could never be checked again once the flag is set.
        """
        if self.env.context.get("recheck_ignored_exceptions"):
            return []
        return super()._get_base_domain()

    def _detect_exceptions(self, rule_info):
        """Evaluate a blocking rule even on a record that is ignored.

        Ignoring a record is what leaves it out of the detections that follow,
        and for a rule that only warns that is the point. A blocking rule is
        the one that may never be skipped: the record may have been ignored
        while only warnings failed and the rule turned blocking afterwards, or
        it may have stopped meeting one it used to meet.
        """
        if rule_info.is_blocking:
            return super(
                BaseExceptionMethod,
                self.with_context(recheck_ignored_exceptions=True),
            )._detect_exceptions(rule_info)
        return super()._detect_exceptions(rule_info)
