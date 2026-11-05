from creme.creme_core.core.search import SearchRegistry, search_registry
from creme.creme_core.models import (
    CremePropertyType,
    CustomEntityType,
    FakeContact,
    FakeOrganisation,
    FakeTodo,
)
from creme.creme_core.tests.base import CremeTestCase, skipIfNotInstalled


class SearchRegistryTestCase(CremeTestCase):
    def test_register(self):
        user = self.get_root_user()

        registry = SearchRegistry()
        models1 = {*registry.models(user)}
        self.assertIn(FakeContact,      models1)
        self.assertIn(FakeOrganisation, models1)
        self.assertNotIn(CremePropertyType, models1)
        self.assertNotIn(FakeTodo,          models1)

        registry.register(CremePropertyType, FakeTodo)
        models2 = {*registry.models(user)}
        self.assertIn(FakeContact,       models2)
        self.assertIn(FakeOrganisation,  models2)
        self.assertIn(CremePropertyType, models2)
        self.assertIn(FakeTodo,          models2)

    def test_custom_entity(self):
        registry = SearchRegistry()

        ce_type = self.get_object_or_fail(CustomEntityType, id=1)
        ce_type.enabled = True
        ce_type.name = 'Lab'
        ce_type.plural_name = 'Labs'
        ce_type.save()

        self.assertIn(
            ce_type.entity_model, {*registry.models(user=self.get_root_user())},
        )

    @skipIfNotInstalled('creme.documents')
    def test_credentials(self):
        from creme import documents

        Document = documents.get_document_model()

        role = self.create_role()
        user = self.create_user(role=role)

        registry = SearchRegistry()
        self.assertNotIn(Document, {*registry.models(user=user)})

        # ---
        role.allowed_apps = ['documents']
        role.save()
        self.assertIn(Document, {*registry.models(user=user)})

    def test_unregister__explicit_registration(self):
        registry = SearchRegistry().register(CremePropertyType, FakeTodo)

        registry.unregister(FakeTodo)
        models = {*registry.models(user=self.get_root_user())}
        self.assertIn(FakeContact,       models)
        self.assertIn(CremePropertyType, models)
        self.assertNotIn(FakeTodo, models)

    def test_unregister__entity(self):
        user = self.get_root_user()
        registry = SearchRegistry().register(CremePropertyType, FakeTodo)

        registry.unregister(FakeContact)
        models1 = {*registry.models(user=user)}
        self.assertIn(FakeOrganisation, models1)
        self.assertNotIn(FakeContact, models1)

        registry.register(FakeContact)
        models2 = {*registry.models(user)}
        self.assertIn(FakeOrganisation, models2)
        self.assertIn(FakeContact, models2)

        registry.unregister(FakeContact)
        self.assertNotIn(FakeContact, {*registry.models(user)})

    def test_global_registry(self):
        self.assertIn(
            CremePropertyType,
            {*search_registry.models(user=self.get_root_user())},
        )
