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
from plone.app.iterate.dexterity.copier import FolderishContentCopier
from plone.app.iterate.dexterity.copier import update_relation_catalog
from plone.dexterity.interfaces import IDexterityFTI
from plone.dexterity.utils import addContentToContainer
from plone.dexterity.utils import createContent
from plone.dexterity.utils import iterSchemata
from z3c.relationfield import RelationValue
from z3c.relationfield.schema import RelationChoice
from z3c.relationfield.schema import RelationList
from zope.annotation.interfaces import IAnnotations
from zope.component import getUtility
from zope.interface import alsoProvides
from zope.schema import getFieldsInOrder


class EEAFolderishContentCopier(FolderishContentCopier):
    """Create working copies whose "Initial version" is complete."""

    def _createWorkingCopyContent(self):
        """Create the working copy object, without adding it to a container."""
        context_portal_type = self.context.portal_type

        if context_portal_type == "Plone Site":
            portal_type = "Document"
        else:
            portal_type = context_portal_type

        obj = createContent(portal_type, id=f"working_copy_of_{self.context.id}")

        # Since the working copy of the Portal is originally a Document,
        # we force its portal_type to "Plone Site", so that the "Plone Site"
        # schema is used.
        if context_portal_type == "Plone Site":
            obj.portal_type = "Plone Site"

        return obj

    def _addWorkingCopyToContainer(self, container, obj):
        """Add the working copy object created by _createWorkingCopyContent."""
        # LRF can't be created at the portal root, and the working copy of the
        # Portal has its portal_type forced to "Plone Site": skip the
        # addable types check for both, like unrestricted_construct_instance.
        check_constraints = self.context.portal_type not in ("LRF", "Plone Site")
        obj = addContentToContainer(container, obj, checkConstraints=check_constraints)

        if self.context.portal_type == "Plone Site":
            # Especially in Classic UI we may get a 404 NotFound on the document
            # because it gets its layout/display from the Plone Site FTI.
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
                except Exception:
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
