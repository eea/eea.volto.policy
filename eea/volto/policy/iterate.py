"""Working copies of folderish content.

plone.app.iterate adds the working copy of folderish content to its folder
empty and fills it in afterwards. The "Initial version" that versioning saves
when it is added is then an empty object without the IWorkingCopy marker:
reverting a working copy to it empties it and makes Apply fail with
403 "Checkin not allowed", even for Managers.

This copier fills in and marks the working copy before adding it, as the fix
proposed for plone.app.iterate does. Remove it, and its registration in
overrides.zcml, once EEA uses a plone.app.iterate release with that fix.
"""

from plone.app.iterate import interfaces
from plone.app.iterate.dexterity.copier import (
    FolderishContentCopier,
    update_relation_catalog,
)
from plone.dexterity.interfaces import IDexterityFTI
from plone.dexterity.utils import addContentToContainer, createContent, iterSchemata
from z3c.relationfield import RelationValue
from z3c.relationfield.schema import RelationChoice, RelationList
from zope.annotation.interfaces import IAnnotations
from zope.component import getUtility
from zope.interface import alsoProvides
from zope.schema import getFieldsInOrder


class EEAFolderishContentCopier(FolderishContentCopier):
    """Create working copies whose "Initial version" is complete."""

    def _createWorkingCopyContent(self):
        """Create the working copy object, without adding it to a container."""
        context_portal_type = self.context.portal_type
        portal_type = (
            "Document" if context_portal_type == "Plone Site" else context_portal_type
        )
        return createContent(portal_type, id=f"working_copy_of_{self.context.id}")

    def _addWorkingCopyToContainer(self, container, obj):
        """Add the working copy object created by _createWorkingCopyContent."""
        check_constraints = self.context.portal_type != "LRF"
        obj = addContentToContainer(container, obj, checkConstraints=check_constraints)

        if self.context.portal_type == "Plone Site":
            obj.portal_type = "Plone Site"
            document_fti = getUtility(IDexterityFTI, name="Document")
            if obj.getLayout() not in document_fti.view_methods:
                obj._setProperty("layout", document_fti.default_view or "view")

        return obj

    def _copyBaseline(self, container):
        # Create the working copy object, but do not add it yet: whatever
        # reacts to it being added, notably the "Initial version" that
        # plone.app.versioningbehavior saves, must see the complete working
        # copy.
        obj = self._createWorkingCopyContent()

        # copy all field values from the baseline to the working copy
        for schema in iterSchemata(self.context):
            for name, field in getFieldsInOrder(schema):
                # Skip read-only fields
                if field.readonly:
                    continue
                if field.__name__ == "id":
                    continue
                try:
                    value = field.get(schema(self.context))
                except Exception:  # noqa: BLE001
                    value = None

                if name == "effective":
                    obj.effective_date = self.context.effective_date
                elif name == "expires":
                    obj.expiration_date = self.context.expiration_date
                elif name == "subjects":
                    obj.setSubject(self.context.Subject())
                elif isinstance(field, RelationList):
                    if value:
                        field.set(
                            obj,
                            [RelationValue(i.to_id) for i in value if not i.isBroken()],
                        )
                elif isinstance(field, RelationChoice):
                    if value and not value.isBroken():
                        field.set(obj, RelationValue(value.to_id))
                else:
                    field.set(obj, value)

        # copy annotations
        wc_annotations = IAnnotations(obj)
        baseline_annotations = IAnnotations(self.context)

        wc_annotations.update(baseline_annotations)
        # Remove plone.folder.order from it to not spoil the wc
        if "plone.folder.ordered.order" in wc_annotations:
            wc_annotations.pop("plone.folder.ordered.order")
        if "plone.folder.ordered.pos" in wc_annotations:
            wc_annotations.pop("plone.folder.ordered.pos")

        # The CheckoutEvent handler marks it too, but only after it is added.
        alsoProvides(obj, interfaces.IWorkingCopy)

        obj = self._addWorkingCopyToContainer(container, obj)

        update_relation_catalog(obj)
        obj.reindexObject()

        return obj
