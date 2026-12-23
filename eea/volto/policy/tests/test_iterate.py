"""Working copies of folderish content, see eea.volto.policy.iterate."""

import unittest

from plone.app.iterate.browser.control import Control
from plone.app.iterate.interfaces import (
    ICheckinCheckoutPolicy,
    IObjectCopier,
    IWorkingCopy,
)
from plone.app.testing import (
    TEST_USER_ID,
    IntegrationTesting,
    applyProfile,
    logout,
    setRoles,
)
from plone.dexterity.fti import DexterityFTI
from zope.annotation.interfaces import IAnnotations
from zope.configuration import xmlconfig

from eea.volto.policy.iterate import EEAFolderishContentCopier
from eea.volto.policy.tests.base import EeaVoltoPolicyLayer


class EeaVoltoPolicyIterateLayer(EeaVoltoPolicyLayer):
    """eea.volto.policy with its overrides and a folderish versioned type."""

    def setUpZope(self, app, configurationContext):
        super().setUpZope(app, configurationContext)
        xmlconfig.string(
            '<configure xmlns="http://namespaces.zope.org/zope">'
            '<includeOverrides package="eea.volto.policy" file="overrides.zcml" />'
            "</configure>",
            context=configurationContext,
        )

    def setUpPloneSite(self, portal):
        super().setUpPloneSite(portal)
        applyProfile(portal, "plone.app.iterate:default")

        fti = DexterityFTI("FolderishPage")
        fti.klass = "plone.dexterity.content.Container"
        fti.behaviors = ("plone.basic", "plone.versioning", "plone.locking")
        fti.global_allow = True
        portal.portal_types._setObject("FolderishPage", fti)

        repo = portal.portal_repository
        repo.setVersionableContentTypes(
            list(repo.getVersionableContentTypes()) + ["FolderishPage"]
        )
        repo.addPolicyForContentType("FolderishPage", "at_edit_autoversion")
        repo.addPolicyForContentType("FolderishPage", "version_on_revert")


EEA_VOLTO_POLICY_ITERATE_INTEGRATION_TESTING = IntegrationTesting(
    bases=(EeaVoltoPolicyIterateLayer(),),
    name="EeaVoltoPolicyIterateLayer:Integration",
)


class TestFolderishWorkingCopy(unittest.TestCase):
    """Initial version and revert of folderish working copies."""

    layer = EEA_VOLTO_POLICY_ITERATE_INTEGRATION_TESTING

    def setUp(self):
        self.portal = self.layer["portal"]
        self.request = self.layer["request"]
        setRoles(self.portal, TEST_USER_ID, ["Manager"])
        self.repo = self.portal.portal_repository
        self.portal.invokeFactory("FolderishPage", "page", title="Baseline title")
        self.page = self.portal["page"]
        self.page.setDescription("Baseline description")

    def checkin_allowed(self, obj):
        IAnnotations(self.request).pop("plone.memoize", None)
        return Control(obj, self.request).checkin_allowed()

    def test_copier_is_overridden(self):
        self.assertIsInstance(IObjectCopier(self.page), EEAFolderishContentCopier)

    def test_initial_version_has_content(self):
        wc = ICheckinCheckoutPolicy(self.page).checkout(self.portal)

        initial = self.repo.retrieve(wc, 0).object
        self.assertEqual(initial.Title(), "Baseline title")
        self.assertEqual(initial.Description(), "Baseline description")
        self.assertTrue(IWorkingCopy.providedBy(initial))

    def test_revert_to_initial_version(self):
        wc = ICheckinCheckoutPolicy(self.page).checkout(self.portal)
        wc.setTitle("Edited title")
        self.repo.save(wc, comment="Edited")

        self.repo.revert(wc, 0)
        wc = self.portal[wc.getId()]

        self.assertTrue(IWorkingCopy.providedBy(wc))
        self.assertEqual(wc.Title(), "Baseline title")
        self.assertEqual(wc.Description(), "Baseline description")
        self.assertTrue(self.checkin_allowed(wc))

        baseline = ICheckinCheckoutPolicy(wc).checkin("")
        self.assertEqual(baseline.Title(), "Baseline title")

    def test_plone_site_working_copy_gets_document_workflow(self):
        self.portal.portal_workflow.setDefaultChain("simple_publication_workflow")
        self.portal.portal_workflow.setChainForPortalTypes(("Plone Site",), ())

        wc = ICheckinCheckoutPolicy(self.portal).checkout(self.portal)

        self.assertEqual(wc.portal_type, "Plone Site")
        self.assertTrue(IWorkingCopy.providedBy(wc))
        self.assertIn("simple_publication_workflow", wc.workflow_history)
        self.assertEqual(
            wc.workflow_history["simple_publication_workflow"][-1]["review_state"],
            "private",
        )

        logout()
        self.assertFalse(
            self.portal.portal_membership.checkPermission("View", wc),
        )
