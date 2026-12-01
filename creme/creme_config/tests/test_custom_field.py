from datetime import date
from functools import partial

from django import forms
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from parameterized import parameterized

from creme.creme_config import bricks
from creme.creme_config.constants import BRICK_STATE_HIDE_DELETED_CFIELDS
from creme.creme_core import workflows
from creme.creme_core.core.entity_filter import (
    EF_CREDENTIALS,
    condition_handler,
    operators,
)
from creme.creme_core.core.value_maker import (
    BooleanMaker,
    DateTimeMaker,
    IntegerMaker,
    NoneMaker,
    StringMaker,
)
from creme.creme_core.core.workflow import WorkflowConditions
from creme.creme_core.creme_jobs import deletor_type
from creme.creme_core.forms import value_maker as maker_fields
from creme.creme_core.models import (
    BrickState,
    CremeEntity,
    CustomField,
    CustomFieldEnum,
    CustomFieldEnumValue,
    CustomFieldMultiEnum,
    DeletionCommand,
    EntityFilter,
    FakeContact,
    FakeOrganisation,
    FakeSector,
    Job,
    Workflow,
)
from creme.creme_core.tests.base import CremeTestCase
from creme.creme_core.tests.views import base as views_base


class CustomFieldsPortalTestCase(views_base.BrickTestCaseMixin, CremeTestCase):
    def test_portal__show_deleted_fields(self):
        self.login_as_root()

        cfield1 = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )
        cfield2 = CustomField.objects.create(
            content_type=FakeOrganisation,
            name='Developed software',
            field_type=CustomField.ENUM,
        )
        cfield3 = CustomField.objects.create(
            content_type=FakeOrganisation,
            name='Baseline',
            field_type=CustomField.STR,
            is_deleted=True,
        )

        response = self.assertGET200(reverse('creme_config__custom_fields'))
        self.assertTemplateUsed(response, 'creme_config/custom_field/portal.html')
        self.assertEqual(
            reverse('creme_core__reload_bricks'),
            response.context.get('bricks_reload_url'),
        )

        brick_node = self.get_brick_node(
            self.get_html_tree(response.content),
            brick=bricks.CustomFieldsBrick,
        )
        self.assertBrickTitleEqual(
            brick_node,
            count=2,
            title='{count} Configured type of resource',
            plural_title='{count} Configured types of resource',
        )
        self.assertCountEqual(
            [cfield1.name, cfield2.name, cfield3.name],
            [
                n.text
                # for n in brick_node.findall('.//td[@class="cfields-config-name"]')
                # for n in brick_node.select('td[class="cfields-config-name"]')
                for n in brick_node.find_all('td', class_='cfields-config-name')
            ],
        )

        def choices_node(cfield):
            url = reverse('creme_config__custom_enums', args=(cfield.id,))
            # return brick_node.find(f'.//a[@href="{url}"]')
            # return brick_node.select_one(f'a[href="{url}"]')
            return brick_node.find('a', href=url)

        self.assertIsNotNone(choices_node(cfield1))
        self.assertIsNotNone(choices_node(cfield2))
        self.assertIsNone(choices_node(cfield3))

    def test_portal__hide_deleted_fields(self):
        user = self.login_as_root_and_get()
        brick_id = bricks.CustomFieldsBrick.id

        state = BrickState(user=user, brick_id=brick_id)
        state.set_extra_data(BRICK_STATE_HIDE_DELETED_CFIELDS, True)
        state.save()

        cfield = CustomField.objects.create(
            content_type=FakeOrganisation,
            name='Developed software',
            field_type=CustomField.MULTI_ENUM,
        )
        CustomField.objects.create(
            content_type=FakeOrganisation,
            name='Baseline',
            field_type=CustomField.STR,
            is_deleted=True,
        )

        response = self.assertGET200(reverse('creme_config__custom_fields'))

        brick_node = self.get_brick_node(
            self.get_html_tree(response.content), brick_id,
        )
        self.assertBrickTitleEqual(
            brick_node,
            count=1,
            title='{count} Configured type of resource',
            plural_title='{count} Configured types of resource',
        )
        self.assertListEqual(
            [cfield.name],
            [
                n.text
                # for n in brick_node.findall('.//td[@class="cfields-config-name"]')
                # for n in brick_node.select('td[class="cfields-config-name"]')
                for n in brick_node.find_all('td', class_='cfields-config-name')
            ],
        )

    def test_brick_hide_deleted_cfields(self):
        user = self.login_as_root_and_get()

        def get_state():
            return BrickState.objects.get_for_brick_id(
                user=user, brick_id=bricks.CustomFieldsBrick.id,
            )

        self.assertIsNone(get_state().pk)

        url = reverse('creme_config__custom_fields_brick_hide_deleted')
        self.assertGET405(url)

        # ---
        self.assertPOST200(url, data={'value': 'true'})
        state1 = get_state()
        self.assertIsNotNone(state1.pk)
        self.assertIs(
            state1.get_extra_data(BRICK_STATE_HIDE_DELETED_CFIELDS),
            True
        )

        # ---
        self.assertPOST200(url, data={'value': '0'})
        self.assertIs(
            get_state().get_extra_data(BRICK_STATE_HIDE_DELETED_CFIELDS),
            False
        )


class CustomFieldFirstCreationTestCase(CremeTestCase):
    def test_int__no_default_value(self):
        self.login_as_standard(admin_4_apps=('creme_core',))
        self.assertFalse(CustomField.objects.all())

        get_ct = ContentType.objects.get_for_model
        ct = get_ct(FakeContact)
        ct_orga = get_ct(FakeOrganisation)

        # Should be ignored when hiding used ContentTypes (deleted)
        CustomField.objects.create(
            content_type=ct_orga,
            name='Programming languages',
            field_type=CustomField.ENUM,
            is_deleted=True,
        )

        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1 (content type, name, type of field, ...)
        response1 = self.assertGET200(url)
        context = response1.context

        self.assertEqual(_('New custom field configuration'), context.get('title'))
        self.assertEqual(_('Next step'),                      context.get('submit_label'))

        with self.assertNoException():
            fields1 = context['form'].fields
            ctypes1 = fields1['content_type'].ctypes
            name_f = fields1['name']
            description_f = fields1['description']
            type_choices = fields1['field_type'].choices

        self.assertIn(ct, ctypes1)
        self.assertIn(ct_orga, ctypes1)

        self.assertTrue(name_f.required)
        self.assertFalse(description_f.required)

        self.assertInChoices(
            value=CustomField.INT, label=_('Integer'), choices=type_choices,
        )
        self.assertInChoices(
            value=CustomField.DATE, label=_('Date'), choices=type_choices,
        )

        name = 'Size'
        field_type = CustomField.INT
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ct.id,
                '0-name':         name,
                '0-field_type':   field_type,
            },
        )
        self.assertNoFormError(response2)

        # Step 2 (constraints)
        self.assertEqual(_('Save the custom field'), response2.context.get('submit_label'))

        with self.assertNoException():
            fields2 = response2.context['form'].fields
            # is_required_f = fields2['is_required']
            requirement_mode_f = fields2['requirement_mode']
            mode_choices = requirement_mode_f.choices

        # self.assertFalse(is_required_f.initial)
        self.assertInChoices(value=1, label=_('Not required'),                choices=mode_choices)
        self.assertInChoices(value=2, label=_('Required'),                    choices=mode_choices)
        self.assertInChoices(value=3, label=_('Required (at creation only)'), choices=mode_choices)
        self.assertEqual(
            CustomField.RequirementMode.NOT_REQUIRED, requirement_mode_f.initial,
        )

        # self.assertCountEqual(['is_required', 'default_value'], fields2.keys())
        self.assertCountEqual(['requirement_mode', 'default_value'], fields2.keys())
        self.assertNotIn('enum_values', fields2)
        self.assertNotIn('enum_order',  fields2)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                # '1-default_value': ''
            },
        ))

        cfield = self.get_alone_element(CustomField.objects.filter(content_type=ct))
        self.assertEqual(name,       cfield.name)
        self.assertEqual(field_type, cfield.field_type)
        self.assertEqual('',         cfield.description)
        # self.assertIs(cfield.is_required, False)
        self.assertEqual(
            CustomField.RequirementMode.NOT_REQUIRED, cfield.requirement_mode,
        )
        self.assertIs(cfield.is_deleted, False)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)

        # ---
        other_creation_response = self.assertGET200(url)
        with self.assertNoException():
            ctypes2 = other_creation_response.context['form'].fields['content_type'].ctypes
        self.assertNotIn(ct, ctypes2)
        self.assertIn(ct_orga, ctypes2)

    def test_int__default_value(self):
        """Default value, required, description."""
        self.login_as_root()
        self.assertFalse(CustomField.objects.all())

        ct = ContentType.objects.get_for_model(FakeContact)

        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1
        name = 'Size'
        description = 'The size of the stuff'
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ct.id,
                '0-name':         name,
                '0-field_type':   CustomField.INT,
                '0-description':  description,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            def_val_f = response2.context['form'].fields['default_value']

        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertEqual(
            _('The default value is used as initial value in the creation forms'),
            def_val_f.help_text,
        )
        self.assertFalse(def_val_f.initial)
        self.assertIsInstance(def_val_f, maker_fields.IntegerMakerField)
        self.assertFalse(def_val_f.required)

        def_val = 13
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                # '1-is_required': 'on',
                '1-requirement_mode': CustomField.RequirementMode.REQUIRED,
                '1-default_value': def_val,
            },
        ))

        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertEqual(description, cfield.description)
        # self.assertIs(cfield.is_required, True)
        self.assertEqual(CustomField.RequirementMode.REQUIRED, cfield.requirement_mode)
        self.assertEqual(IntegerMaker(def_val), cfield.default_value_maker)

    def test_enum(self):
        """Default value, required, description."""
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)

        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1
        name = 'Size'
        field_type = CustomField.ENUM
        response1 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ct.id,
                '0-name':         name,
                '0-field_type':   field_type,
            },
        )
        self.assertNoFormError(response1)

        # Step 2
        with self.assertNoException():
            fields2 = response1.context['form'].fields
            enum_values_f = fields2['enum_values']
            enum_order_f = fields2['enum_order']

        self.assertNotIn('default_value', fields2)

        self.assertIsInstance(enum_values_f, forms.CharField)
        self.assertEqual(_('Available choices'), enum_values_f.label)
        self.assertTrue(enum_values_f.required)

        self.assertIsInstance(enum_order_f, forms.ChoiceField)
        self.assertTrue(enum_order_f.required)
        self.assertEqual(CustomField.EnumOrder.ID, enum_order_f.initial)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Eva01\nEva02\nEva03',
                '1-enum_order': CustomField.EnumOrder.ID,
            },
        ))

        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertEqual(field_type, cfield.field_type)
        self.assertEqual(CustomField.EnumOrder.ID, cfield.enum_order)
        self.assertListEqual(
            ['Eva01', 'Eva02', 'Eva03'],
            [*CustomFieldEnumValue.objects.filter(custom_field=cfield)
                                          .order_by('id')
                                          .values_list('value', flat=True)],
        )

    def test_enum__order__manual(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)

        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1
        name = 'Size'
        field_type = CustomField.ENUM
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ct.id,
                '0-name': name,
                '0-field_type': field_type,
            },
        ))

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Eva01\nEva02\nEva03',
                '1-enum_order': CustomField.EnumOrder.MANUAL,
            },
        ))

        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertEqual(field_type, cfield.field_type)
        self.assertEqual(CustomField.EnumOrder.MANUAL, cfield.enum_order)
        self.assertListEqual(
            [('Eva01', 1), ('Eva02', 2), ('Eva03', 3)],
            [*CustomFieldEnumValue.objects.filter(custom_field=cfield)
                                          .order_by('id')
                                          .values_list('value', 'order')],
        )

    def test_enum__empty_choices_list(self):
        self.login_as_root()
        ct = ContentType.objects.get_for_model(FakeContact)
        self.assertFalse(CustomField.objects.filter(content_type=ct))

        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ct.id,
                '0-name': 'EVA',
                '0-field_type': CustomField.ENUM,
            },
        ))

        # Step 2
        response2 = self.assertPOST200(
            url, data={step_key: '1', '1-enum_values': ' \n \n '},
        )
        self.assertFormError(
            self.get_form_or_fail(response2),
            field='enum_values',
            errors=_('This field is required.'),
        )

    def test_enum__duplicated_choice(self):
        self.login_as_root()
        url = reverse('creme_config__create_first_ctype_custom_field')
        step_key = 'custom_field_first_creation_wizard-current_step'

        # Step 1
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '0',
                '0-content_type': ContentType.objects.get_for_model(FakeContact).id,
                '0-name': 'EVA',
                '0-field_type': CustomField.ENUM,
            },
        ))

        # Step 2
        response2 = self.assertPOST200(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Eva01\nEva02\nEva01',
                '1-enum_order': CustomField.EnumOrder.ID,
            },
        )
        self.assertFormError(
            self.get_form_or_fail(response2),
            field='enum_values',
            errors=_('The choice «{}» is duplicated.').format('Eva01'),
        )

    def test_forbidden(self):
        self.login_as_standard()  # admin_4_apps=('creme_core',)
        self.assertGET403(reverse('creme_config__create_first_ctype_custom_field'))


class CustomFieldCreationTestCase(CremeTestCase):
    def test_int__no_default_value(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        get_ct = ContentType.objects.get_for_model
        contact_ct = get_ct(FakeContact)
        orga_ct    = get_ct(FakeOrganisation)

        name = 'Size (m)'
        create_cf = CustomField.objects.create
        create_cf(content_type=contact_ct, field_type=CustomField.BOOL, name='Operational?')
        # Same name but not same ContentType
        create_cf(content_type=orga_ct, field_type=CustomField.INT,  name=name)

        url = reverse('creme_config__create_custom_field', args=(contact_ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1 (name, type, ...)
        context = self.assertGET200(url).context
        self.assertEqual(
            _('New custom field for «{model}»').format(model='Test Contact'),
            context.get('title'),
        )
        self.assertEqual(_('Next step'), context.get('submit_label'))

        with self.assertNoException():
            fields1 = context['form'].fields
            name_f = fields1['name']
            description_f = fields1['description']
            type_choices = fields1['field_type'].choices

        self.assertTrue(name_f.required)
        self.assertFalse(description_f.required)

        self.assertInChoices(
            value=CustomField.INT, label=_('Integer'), choices=type_choices,
        )
        self.assertInChoices(
            value=CustomField.DATE, label=_('Date'), choices=type_choices,
        )
        self.assertInChoices(
            value=CustomField.ENUM, label=_('Choice list'), choices=type_choices,
        )
        self.assertInChoices(
            value=CustomField.MULTI_ENUM, label=_('Multiple choice list'), choices=type_choices,
        )

        field_type = CustomField.INT
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': field_type,
            },
        )
        self.assertNoFormError(response2)

        # Step 2 (constraints)
        self.assertEqual(_('Save the custom field'), response2.context.get('submit_label'))

        with self.assertNoException():
            fields2 = response2.context['form'].fields
            # is_required_f = fields2['is_required']
            requirement_mode_f = fields2['requirement_mode']

        # self.assertFalse(is_required_f.initial)
        NOT_REQUIRED = CustomField.RequirementMode.NOT_REQUIRED
        self.assertEqual(NOT_REQUIRED, requirement_mode_f.initial)
        # self.assertCountEqual(['is_required', 'default_value'], fields2.keys())
        self.assertCountEqual(['requirement_mode', 'default_value'], fields2.keys())
        self.assertNotIn('enum_values', fields2)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': NOT_REQUIRED,
                # '1-default_value': ''
            },
        ))

        cfields = CustomField.objects.filter(content_type=contact_ct).order_by('id')
        self.assertEqual(2, len(cfields))

        cfield = cfields[1]
        self.assertEqual(name, cfield.name)
        # self.assertFalse(cfield.is_required)
        self.assertEqual(NOT_REQUIRED, cfield.requirement_mode)
        self.assertFalse(cfield.description)
        self.assertEqual(field_type, cfield.field_type)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)

    def test_int__default_value(self):
        "Default value, required, description."
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeContact)
        CustomField.objects.create(
            content_type=ct, field_type=CustomField.BOOL, name='Operational?',
        )
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'Size'
        description = 'Size of the stuff'
        field_type = CustomField.INT
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': field_type,
                '0-description': description,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            def_val_f = response2.context['form'].fields['default_value']

        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.initial)
        self.assertIsInstance(def_val_f, maker_fields.IntegerMakerField)
        self.assertFalse(def_val_f.required)

        def_val = 42
        REQUIRED = CustomField.RequirementMode.REQUIRED
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                # '1-is_required': 'on',
                '1-requirement_mode': REQUIRED,
                '1-default_value': def_val,
            },
        ))

        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertEqual(description, cfield.description)
        # self.assertTrue(cfield.is_required)
        self.assertEqual(REQUIRED, cfield.requirement_mode)
        self.assertEqual(IntegerMaker(def_val), cfield.default_value_maker)

    def test_decimal(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        response = self.client.post(
            reverse('creme_config__create_custom_field', args=(ct.id,)),
            data={
                'custom_field_creation_wizard-current_step': '0',
                '0-name': 'Power',
                '0-field_type': CustomField.FLOAT,
            },
        )
        self.assertNoFormError(response)

        with self.assertNoException():
            def_val_f = response.context['form'].fields['default_value']

        self.assertIsInstance(def_val_f, maker_fields.DecimalMakerField)
        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.required)
        self.assertIsNone(def_val_f.initial)

    def test_bool(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'Operational?'
        field_type = CustomField.BOOL
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': field_type,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            def_val_f = response2.context['form'].fields['default_value']

        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertIsNone(def_val_f.initial)
        self.assertIsInstance(def_val_f, forms.BooleanField)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-default_value': 'true',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
            },
        ))
        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertEqual(BooleanMaker(True), cfield.default_value_maker)

    def test_str(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        response = self.client.post(
            reverse('creme_config__create_custom_field', args=(ct.id,)),
            data={
                'custom_field_creation_wizard-current_step': '0',
                '0-name': 'Nickname',
                '0-field_type': CustomField.STR,
            },
        )
        self.assertNoFormError(response)

        with self.assertNoException():
            def_val_f = response.context['form'].fields['default_value']

        self.assertIsInstance(def_val_f, maker_fields.StringMakerField)
        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.required)
        self.assertIsNone(def_val_f.initial)
        self.assertEqual(100, def_val_f.max_length)

    def test_text(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        response = self.client.post(
            reverse('creme_config__create_custom_field', args=(ct.id,)),
            data={
                'custom_field_creation_wizard-current_step': '0',
                '0-name': 'Extra info',
                '0-field_type': CustomField.TEXT,
            },
        )
        self.assertNoFormError(response)

        with self.assertNoException():
            def_val_f = response.context['form'].fields['default_value']

        self.assertIsInstance(def_val_f, maker_fields.StringMakerField)
        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.required)
        self.assertIsNone(def_val_f.initial)
        self.assertIsNone(def_val_f.max_length)

    def test_date(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'First fight'
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': CustomField.DATE,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            def_val_f = response2.context['form'].fields['default_value']

        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.required)
        self.assertIsInstance(def_val_f, maker_fields.DateMakerField)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
            },
        ))
        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)

    def test_datetime(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'First fight'
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': CustomField.DATETIME,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            def_val_f = response2.context['form'].fields['default_value']

        self.assertEqual(_('Default value'), def_val_f.label)
        self.assertFalse(def_val_f.required)
        self.assertIsInstance(def_val_f, maker_fields.DateTimeMakerField)

        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
            },
        ))
        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)

    def test_enum(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'EVA'
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': CustomField.ENUM,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            fields2 = response2.context['form'].fields
            enum_values_f = fields2['enum_values']

        self.assertNotIn('default_value', fields2)

        self.assertIsInstance(enum_values_f, forms.CharField)
        self.assertEqual(_('Available choices'), enum_values_f.label)
        self.assertTrue(enum_values_f.required)

        enum_order = CustomField.EnumOrder.ID
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Eva01\nEva02\nEva03',
                '1-enum_order': enum_order,
            },
        ))
        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)
        self.assertEqual(enum_order, cfield.enum_order)
        self.assertEqual(
            ['Eva01', 'Eva02', 'Eva03'],
            [*CustomFieldEnumValue.objects.filter(custom_field=cfield)
                                          .order_by('id')
                                          .values_list('value', flat=True)],
        )

    # TODO: add Minion.is_default before?
    # def test_enum__default_value(self):
    #     self.login_as_root()
    #
    #     ct = ContentType.objects.get_for_model(FakeOrganisation)
    #     url = reverse('creme_config__create_custom_field', args=(ct.id,))
    #     step_key = 'custom_field_creation_wizard-current_step'
    #     name = 'EVA'
    #     self.assertNoFormError(self.client.post(
    #         url,
    #         data={
    #             step_key: '0',
    #             '0-name': name,
    #             '0-field_type': CustomField.ENUM,
    #         },
    #     ))
    #     self.assertNoFormError(self.client.post(
    #         url,
    #         data={
    #             step_key: '1',
    #             '1-default_value': 'Eva02',
    #             '1-enum_values': 'Eva01\nEva02\nEva03',
    #         },
    #     ))
    #     cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
    #     enum_values = dict(
    #         CustomFieldEnumValue.objects.filter(custom_field=cfield)
    #                                     .values_list('value', 'id')
    #     )
    #     self.assertCountEqual(['Eva01', 'Eva02', 'Eva03'], enum_values.keys())
    #     self.assertEqual(enum_values['Eva02'], cfield.default_value)

    def test_enum__empty_choices_list(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeContact)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': 'EVA',
                '0-field_type': CustomField.ENUM,
            },
        ))

        # Step 2
        response2 = self.assertPOST200(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': ' \n \n ',  # <==
            },
        )
        self.assertFormError(
            self.get_form_or_fail(response2),
            field='enum_values',
            errors=_('This field is required.'),
        )

    def test_enum__duplicated_choice(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeContact)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': 'EVA',
                '0-field_type': CustomField.ENUM,
            },
        ))

        # Step 2
        response2 = self.assertPOST200(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Eva01\nEva02\nEva01',  # <==
                '1-enum_order': CustomField.EnumOrder.ID,
            },
        )
        self.assertFormError(
            self.get_form_or_fail(response2),
            field='enum_values',
            errors=_('The choice «{}» is duplicated.').format('Eva01'),
        )

    def test_multi_enum(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeOrganisation)
        url = reverse('creme_config__create_custom_field', args=(ct.id,))
        step_key = 'custom_field_creation_wizard-current_step'

        # Step 1
        name = 'Weapon'
        response2 = self.client.post(
            url,
            data={
                step_key: '0',
                '0-name': name,
                '0-field_type': CustomField.MULTI_ENUM,
            },
        )
        self.assertNoFormError(response2)

        # Step 2
        with self.assertNoException():
            fields2 = response2.context['form'].fields
            enum_values_f = fields2['enum_values']

        self.assertNotIn('default_value', fields2)
        self.assertEqual(_('Available choices'), enum_values_f.label)

        enum_order = CustomField.EnumOrder.LABEL
        self.assertNoFormError(self.client.post(
            url,
            data={
                step_key: '1',
                '1-requirement_mode': CustomField.RequirementMode.NOT_REQUIRED,
                '1-enum_values': 'Progressive knife\nRifle',
                '1-enum_order': enum_order,
            },
        ))

        cfield = self.get_object_or_fail(CustomField, content_type=ct, name=name)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)
        self.assertEqual(enum_order, cfield.enum_order)
        self.assertCountEqual(
            ['Progressive knife', 'Rifle'],
            [*CustomFieldEnumValue.objects.filter(custom_field=cfield)
                                  .values_list('value', flat=True)],
        )

    def test_error__uniqueness(self):
        "content_type + name => unique together."
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeContact)
        name = 'Rating'
        CustomField.objects.create(content_type=ct, name=name, field_type=CustomField.FLOAT)

        field_type = CustomField.INT
        response = self.assertPOST200(
            reverse('creme_config__create_custom_field', args=(ct.id,)),
            data={
                'custom_field_creation_wizard-current_step': '0',
                '0-name':       name,
                '0-field_type': field_type,
            },
        )
        self.assertFormError(
            self.get_form_or_fail(response),
            field='name',
            errors=_('There is already a custom field with this name.'),
        )


class CustomFieldEditionTestCase(CremeTestCase):
    def test_str(self):
        """Fields: name, requirement_mode, description."""
        self.login_as_standard(admin_4_apps=('creme_core',))

        name = 'nickname'
        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name=name,
            field_type=CustomField.STR,
        )
        # self.assertFalse(cfield.is_required)
        self.assertEqual(
            CustomField.RequirementMode.NOT_REQUIRED, cfield.requirement_mode,
        )

        url = reverse('creme_config__edit_custom_field', args=(cfield.id,))
        response = self.assertGET200(url)
        self.assertTemplateUsed(response, 'creme_core/generics/blockform/edit-popup.html')
        self.assertEqual(
            _('Edit «{object}»').format(object=cfield),
            response.context.get('title'),
        )
        self.assertNotIn('enum_order', response.context['form'].fields)

        # Set name & requirement_mode ---
        name = name.title()
        REQUIRED = CustomField.RequirementMode.REQUIRED
        self.assertNoFormError(self.client.post(
            url,
            data={
                'name': name,
                # 'is_required': 'on',
                'requirement_mode': REQUIRED,
            },
        ))

        cfield = self.refresh(cfield)
        self.assertEqual(name, cfield.name)
        self.assertFalse(cfield.description)
        # self.assertTrue(cfield.is_required)
        self.assertEqual(REQUIRED, cfield.requirement_mode)
        self.assertIsInstance(cfield.default_value_maker, NoneMaker)

        # Set description ---
        description = 'This is the description'
        self.assertNoFormError(self.client.post(
            url,
            data={
                'name': cfield.name,
                # 'is_required': cfield.is_required,
                'requirement_mode': cfield.requirement_mode,
                'description': description,
            },
        ))
        self.assertEqual(description, self.refresh(cfield).description)

    def test_default_value__add(self):
        self.login_as_root()

        name = 'Surname'
        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name=name,
            field_type=CustomField.STR,
        )
        # self.assertFalse(cfield.is_required)

        url = reverse('creme_config__edit_custom_field', args=(cfield.id,))

        # GET ---
        response1 = self.assertGET200(url)
        with self.assertNoException():
            def_value_f = response1.context['form'].fields['default_value']
        self.assertIsInstance(def_value_f, maker_fields.StringMakerField)
        self.assertEqual(_('Default value'), def_value_f.label)
        self.assertEqual(
            _('The default value is used as initial value in the creation forms'),
            def_value_f.help_text,
        )

        # POST ---
        def_value = 'Dude'
        self.assertNoFormError(self.client.post(
            url,
            data={
                'name': cfield.name,
                'requirement_mode': cfield.requirement_mode,
                'default_value': def_value,
            },
        ))
        self.assertEqual(
            StringMaker(def_value), self.refresh(cfield).default_value_maker,
        )

    def test_default_value__remove(self):
        self.login_as_root()

        def_value = 'Buddy'
        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Surname',
            field_type=CustomField.STR,
            default_value_maker=StringMaker(def_value),
        )

        url = reverse('creme_config__edit_custom_field', args=(cfield.id,))

        # GET ---
        response1 = self.assertGET200(url)
        with self.assertNoException():
            def_value_f = response1.context['form'].fields['default_value']
        self.assertIsInstance(def_value_f, maker_fields.StringMakerField)
        self.assertEqual(StringMaker(def_value), def_value_f.initial)

        # POST ---
        self.assertNoFormError(self.client.post(
            url, data={'name': cfield.name, 'requirement_mode': cfield.requirement_mode},
        ))
        self.assertIsInstance(self.refresh(cfield).default_value_maker, NoneMaker)

    def test_default_value__not_available(self):
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Personal web-site',
            field_type=CustomField.URL,
        )

        url = reverse('creme_config__edit_custom_field', args=(cfield.id,))

        # GET ---
        response1 = self.assertGET200(url)
        with self.assertNoException():
            fields = response1.context['form'].fields
        self.assertNotIn('default_value', fields)

        # POST ---
        self.assertNoFormError(self.client.post(
            url, data={'name': cfield.name, 'requirement_mode': cfield.requirement_mode},
        ))
        self.assertIsInstance(self.refresh(cfield).default_value_maker, NoneMaker)

    def test_default_value__datetime(self):
        self.login_as_root()

        def_value = self.create_datetime(year=2026, month=1, day=1, hour=12)
        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Surname',
            field_type=CustomField.DATETIME,
            default_value_maker=DateTimeMaker.from_datetime(def_value),
        )

        response = self.assertGET200(
            reverse('creme_config__edit_custom_field', args=(cfield.id,))
        )
        with self.assertNoException():
            def_value_f = response.context['form'].fields['default_value']

        self.assertIsInstance(def_value_f, maker_fields.DateTimeMakerField)
        self.assertEqual(
            DateTimeMaker.from_datetime(def_value), def_value_f.initial,
        )

    @parameterized.expand([
        CustomField.ENUM,
        CustomField.MULTI_ENUM,
    ])
    def test_enum(self, field_type):
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Languages',
            field_type=field_type,
            enum_order=CustomField.EnumOrder.LABEL,
        )

        url = reverse('creme_config__edit_custom_field', args=(cfield.id,))
        response1 = self.assertGET200(url)
        with self.assertNoException():
            form1 = response1.context['form']
            enum_order_f = form1.fields['enum_order']

        self.assertIsInstance(enum_order_f, forms.ChoiceField)
        self.assertEqual(cfield.enum_order, form1.initial.get('enum_order'))

        # POST ---
        enum_order = CustomField.EnumOrder.LABEL
        self.assertNoFormError(self.client.post(
            url,
            data={
                'name': cfield.name,
                'requirement_mode': cfield.requirement_mode,
                'enum_order': enum_order,
            },
        ))
        self.assertEqual(enum_order, self.refresh(cfield).enum_order)

    def test_error__uniqueness(self):
        """content_type + name => unique together."""
        self.login_as_root()

        name = 'Nickname'
        create_cfield = partial(
            CustomField.objects.create,
            content_type=FakeContact, field_type=CustomField.STR,
        )
        create_cfield(name=name)
        cfield2 = create_cfield(name='Label')

        response = self.assertPOST200(
            reverse('creme_config__edit_custom_field', args=(cfield2.id,)),
            data={'name': name},
        )
        self.assertFormError(
            self.get_form_or_fail(response),
            field='name',
            errors=_('There is already a custom field with this name.'),
        )

    def test_error__deleted(self):
        """is_deleted == True  => error."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.STR,
            name='Nickname',
            is_deleted=True,
        )
        self.assertContains(
            self.client.get(
                reverse('creme_config__edit_custom_field', args=(cfield.id,)),
            ),
            _('This custom field is deleted.'),
            status_code=409,
        )


class CustomFieldsDeletionTestCase(views_base.DeletionTestCaseMixin, CremeTestCase):
    def test_deletion(self):
        user = self.login_as_standard(admin_4_apps=('creme_core',))

        create_cf = partial(CustomField.objects.create, content_type=FakeContact)
        cfield1 = create_cf(name='Day',       field_type=CustomField.DATETIME)
        cfield2 = create_cf(name='Languages', field_type=CustomField.ENUM)
        cfield3 = create_cf(name='Hobbies',   field_type=CustomField.MULTI_ENUM)

        create_evalue = CustomFieldEnumValue.objects.create
        eval21 = create_evalue(custom_field=cfield2, value='C')
        eval22 = create_evalue(custom_field=cfield2, value='Python')
        eval31 = create_evalue(custom_field=cfield3, value='Programming')
        eval32 = create_evalue(custom_field=cfield3, value='Diving')

        # An entity exists, but it uses another CustomField
        linus = FakeContact.objects.create(user=user, first_name='Linus', last_name='Torvalds')
        enum3 = CustomFieldEnum.objects.create(
            entity=linus,
            custom_field=cfield3,
            value=eval32,
        )

        url = reverse('creme_config__delete_custom_field')
        data = {'id': cfield2.id}
        self.assertPOST200(url, data=data)

        cfield2 = self.assertStillExists(cfield2)
        self.assertTrue(cfield2.is_deleted)

        # Delete definitely ---------
        self.assertPOST200(url, data=data)
        self.assertStillExists(cfield1)
        self.assertStillExists(cfield3)

        self.assertDoesNotExist(cfield2)

        self.assertStillExists(eval31)
        self.assertStillExists(eval32)
        self.assertDoesNotExist(eval21)
        self.assertDoesNotExist(eval22)

        self.assertStillExists(enum3)

    def test_deletion__used_by_entities(self):
        "Try to delete definitely, but related value."
        user = self.login_as_standard(admin_4_apps=('creme_core',))

        create_cf = partial(CustomField.objects.create, content_type=FakeContact)
        cfield1 = create_cf(name='Languages', field_type=CustomField.ENUM, is_deleted=True)
        cfield2 = create_cf(name='Hobbies',   field_type=CustomField.MULTI_ENUM)

        create_evalue = CustomFieldEnumValue.objects.create
        eval11 = create_evalue(custom_field=cfield1, value='C')
        create_evalue(custom_field=cfield1, value='Python')
        create_evalue(custom_field=cfield2, value='Programming')
        create_evalue(custom_field=cfield2, value='Reading')

        linus = FakeContact.objects.create(user=user, first_name='Linus', last_name='Torvalds')
        enum1 = CustomFieldEnum.objects.create(
            entity=linus,
            custom_field=cfield1,
            value=eval11,
        )
        self.assertContains(
            self.client.post(
                reverse('creme_config__delete_custom_field'),
                data={'id': cfield1.id},
            ),
            ngettext(
                'This custom field is still used by {count} entity, so it cannot be deleted.',
                'This custom field is still used by {count} entities, so it cannot be deleted.',
                1
            ).format(count=1),
            status_code=409,
        )

        self.assertStillExists(cfield1)
        self.assertStillExists(eval11)
        self.assertStillExists(enum1)

    def test_deletion__used_by_efilter(self):
        self.login_as_root()

        create_cf = partial(
            CustomField.objects.create,
            content_type=FakeContact, field_type=CustomField.INT, is_deleted=True,
        )
        cfield1 = create_cf(name='HP')
        cfield2 = create_cf(name='MP')

        build_cond = condition_handler.CustomFieldConditionHandler.build_condition
        efilter1 = EntityFilter.objects.smart_update_or_create(
            'creme_config-tests_views_cfield1',
            name='Tanks', model=FakeContact,
            is_custom=True,
            conditions=[
                build_cond(custom_field=cfield1, operator=operators.GTE, values=[1000]),
            ],
        )
        efilter2 = EntityFilter.objects.create(
            id='creme_config-tests_views_cfield2',
            name='Mid',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [
                build_cond(
                    custom_field=cfield1, operator=operators.GTE, values=[160],
                    filter_type=EF_CREDENTIALS,
                ),
            ],
            check_cycles=False, check_privacy=False,
        )
        EntityFilter.objects.smart_update_or_create(
            'creme_config-tests_views_cfield3',
            name='Magician', model=FakeContact,
            is_custom=True,
            conditions=[
                build_cond(custom_field=cfield2, operator=operators.GTE, values=[1000]),
            ],
        )

        response = self.assertPOST409(
            reverse('creme_config__delete_custom_field'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            data={'id': cfield1.id},
        )
        # self.assertHTMLEqual(
        #     _(
        #         'The custom field cannot be deleted because it is used in '
        #         'filter conditions: {filters}'
        #     ).format(
        #         filters=(
        #             f'<ul class="limited-list">'
        #             f'<li>{efilter2.name} *{_("Credentials filter")}*</li>'
        #             f'<li>'
        #             f'<a href="{efilter1.get_absolute_url()}" target="_blank">
        #             {efilter1.name}</a>'
        #             f'</li>'
        #             f'</ul>'
        #         ),
        #     ),
        #     response.text,
        # )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This custom field can not be deleted because of its links with other elements:'
            ),
            dependencies=[efilter1, efilter2]
        )
        self.assertStillExists(cfield1)
        self.assertStillExists(efilter1)

    def test_deletion__used_by_efilter__date(self):
        self.login_as_root()

        cfield = CustomField.objects.create(
            name='First fight', content_type=FakeContact,
            field_type=CustomField.DATE, is_deleted=True,
        )
        efilter = EntityFilter.objects.smart_update_or_create(
            'creme_config-tests_views_cfield',
            name='Summer!', model=FakeContact,
            is_custom=True,
            conditions=[
                condition_handler.DateCustomFieldConditionHandler.build_condition(
                    custom_field=cfield, start=date(year=2025, month=6, day=21),
                ),
            ],
        )
        response = self.assertPOST409(
            reverse('creme_config__delete_custom_field'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            data={'id': cfield.id},
        )
        # self.assertHTMLEqual(
        #     _(
        #         'The custom field cannot be deleted because it is used in '
        #         'filter conditions: {filters}'
        #     ).format(
        #         filters=(
        #             f'<a href="{efilter.get_absolute_url()}" target="_blank">'
        #             f'{efilter.name}'
        #             f'</a>'
        #         ),
        #     ),
        #     response.text,
        # )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This custom field can not be deleted because of its links '
                'with other elements:'
            ),
            dependencies=[efilter],
        )

    def test_deletion__used_by_workflow(self):
        self.login_as_root()

        create_cf = partial(
            CustomField.objects.create,
            content_type=FakeContact, field_type=CustomField.INT, is_deleted=True,
        )
        cfield1 = create_cf(name='HP')
        cfield2 = create_cf(name='MP')

        build_cond = condition_handler.CustomFieldConditionHandler.build_condition
        model = FakeContact
        trigger = workflows.EntityCreationTrigger(model=model)
        source = workflows.CreatedEntitySource(model=model)
        wf1 = Workflow.objects.create(
            title='Flow #1',
            content_type=model,
            trigger=trigger,
            conditions=WorkflowConditions().add(
                source=source,
                conditions=[
                    build_cond(custom_field=cfield1, operator=operators.GTE, values=[1000]),
                ],
            ),
            # actions=[],
        )
        Workflow.objects.create(
            title='Flow on other cfield',
            content_type=model,
            trigger=trigger,
            conditions=WorkflowConditions().add(
                source=source,
                conditions=[
                    build_cond(custom_field=cfield2, operator=operators.GTE, values=[1000]),
                ],
            ),
            # actions=[],
        )
        wf3 = Workflow.objects.create(
            title='Flow #3',
            content_type=model,
            trigger=trigger,
            conditions=WorkflowConditions().add(
                source=source,
                conditions=[
                    build_cond(custom_field=cfield1, operator=operators.GTE, values=[1500]),
                ],
            ),
            # actions=[],
        )

        response = self.assertPOST409(
            reverse('creme_config__delete_custom_field'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            data={'id': cfield1.id},
        )
        # self.assertHTMLEqual(
        #     _(
        #         'The custom field cannot be deleted because it is used by '
        #         'conditions of Workflow: {workflows}'
        #     ).format(workflows=f'«{wf1.title}», «{wf3.title}»'),
        #     response.text,
        # )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This custom field can not be deleted because of its links '
                'with other elements:'
            ),
            dependencies=[wf1, wf3],
        )
        self.assertStillExists(cfield1)
        self.assertStillExists(wf1)

    def test_deletion__used_by_workflow__date(self):
        self.login_as_root()

        model = FakeContact
        cfield = CustomField.objects.create(
            name='First fight', content_type=model,
            field_type=CustomField.DATE, is_deleted=True,
        )
        wf = Workflow.objects.create(
            title='My Flow',
            content_type=model,
            trigger=workflows.EntityCreationTrigger(model=model),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=model),
                conditions=[
                    condition_handler.DateCustomFieldConditionHandler.build_condition(
                        custom_field=cfield, start=date(year=2025, month=6, day=21),
                    ),
                ],
            ),
            # actions=[],
        )
        response = self.assertPOST409(
            reverse('creme_config__delete_custom_field'),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
            data={'id': cfield.id},
        )
        # self.assertHTMLEqual(
        #     _(
        #         'The custom field cannot be deleted because it is used by '
        #         'conditions of Workflow: {workflows}'
        #     ).format(workflows=f'«{wf.title}»'),
        #     response.text,
        # )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This custom field can not be deleted because of its links '
                'with other elements:'
            ),
            dependencies=[wf],
        )

    def test_deletion__no_app_perms(self):
        """Not allowed."""
        self.login_as_standard()  # admin_4_apps=('creme_core',)

        cfield = CustomField.objects.create(
            name='Day',
            content_type=FakeContact,
            field_type=CustomField.DATETIME,
        )

        self.assertPOST403(
            reverse('creme_config__delete_custom_field'),
            data={'id': cfield.id},
        )

    def test_restoration(self):
        self.login_as_root()

        cfield = CustomField.objects.create(
            name='Day',
            content_type=FakeContact,
            field_type=CustomField.DATETIME,
            is_deleted=True,
        )
        self.assertPOST200(
            reverse('creme_config__restore_custom_field'),
            data={'id': cfield.id},
        )

        cfield = self.assertStillExists(cfield)
        self.assertFalse(cfield.is_deleted)

    def test_restoration__forbidden(self):
        self.login_as_standard()  # admin_4_apps=('creme_core',)

        cfield = CustomField.objects.create(
            name='Day',
            content_type=FakeContact,
            field_type=CustomField.DATETIME,
            is_deleted=True,
        )

        self.assertPOST403(
            reverse('creme_config__restore_custom_field'),
            data={'id': cfield.id},
        )


class CustomFieldEnumValuesTestCase(views_base.BrickTestCaseMixin,
                                    views_base.DeletionTestCaseMixin,
                                    CremeTestCase):
    def test_enum_values_detail(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        ct = ContentType.objects.get_for_model(FakeContact)
        create_cfield = partial(CustomField.objects.create, content_type=ct)
        cfield1 = create_cfield(name='Countries', field_type=CustomField.ENUM)

        response = self.assertGET200(
            reverse('creme_config__custom_enums', args=(cfield1.id,))
        )
        self.assertTemplateUsed(
            response,
            'creme_config/custom_field/enums.html'
        )
        context = response.context
        self.assertEqual(cfield1, context.get('custom_field'))
        self.assertEqual(
            reverse('creme_config__reload_custom_enum_brick', args=(cfield1.id,)),
            context.get('bricks_reload_url'),
        )

        self.get_brick_node(
            self.get_html_tree(response.content),
            brick=bricks.CustomEnumsBrick,
        )

        cfield2 = create_cfield(
            name='Programming languages', field_type=CustomField.MULTI_ENUM,
        )
        self.assertGET200(
            reverse('creme_config__custom_enums', args=(cfield2.id,))
        )

        cfield3 = create_cfield(name='Details', field_type=CustomField.STR)
        self.assertGET409(
            reverse('creme_config__custom_enums', args=(cfield3.id,))
        )

    def test_add_enum_values(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        ct = ContentType.objects.get_for_model(FakeContact)
        create_cfield = partial(
            CustomField.objects.create,
            content_type=ct, field_type=CustomField.ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')
        cfield2 = create_cfield(name='Countries')

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        create_evalue(value='C',    order=2)
        create_evalue(value='ABC',  order=1)
        create_evalue(value='Java', order=4)
        # Should be ignored (as duplicate, for order)
        create_evalue(value='Haskell', custom_field=cfield2, order=7)

        url = reverse('creme_config__add_custom_enums', args=(cfield1.id,))
        self.assertGET200(url)

        response = self.client.post(url, data={'choices': 'C++\nHaskell'})
        self.assertNoFormError(response)

        self.assertEqual(
            [('C', 2), ('ABC', 1), ('Java', 4), ('C++', 5), ('Haskell', 6)],
            [
                *CustomFieldEnumValue.objects.filter(
                    custom_field=cfield1,
                ).order_by('id').values_list('value', 'order'),
            ],
        )

    def test_add_enum_values__no_existing_choice(self):
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact, field_type=CustomField.ENUM,
            name='Programming languages',
        )
        self.assertNoFormError(self.client.post(
            reverse('creme_config__add_custom_enums', args=(cfield.id,)),
            data={'choices': 'C++\nHaskell'},
        ))
        self.assertEqual(
            [('C++', 1), ('Haskell', 2)],
            [
                *CustomFieldEnumValue.objects.filter(
                    custom_field=cfield,
                ).order_by('id').values_list('value', 'order'),
            ],
        )

    def test_add_enum_values__duplicated_choice(self):
        """MULTI_ENUM + duplicated choice."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval1 = create_evalue(value='C')
        create_evalue(value='Java')

        url = reverse('creme_config__add_custom_enums', args=(cfield.id,))
        data = {
            'choices': f'C++\n{eval1.value}',
        }

        response1 = self.assertPOST200(url, data=data)
        self.assertFormError(
            self.get_form_or_fail(response1),
            field='choices',
            errors=_('The choice «{}» is duplicated.').format(eval1.value),
        )

        response2 = self.assertPOST200(
            url,
            data={
                **data,
                'choices': 'Ocaml\nErlang\nOcaml',
            },
        )
        self.assertFormError(
            self.get_form_or_fail(response2),
            field='choices',
            errors=_('The choice «{}» is duplicated.').format('Ocaml'),
        )

    def test_add_enum_values__bad_type(self):
        """Not Enum type => error."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.STR,
        )
        self.assertGET409(
            reverse('creme_config__add_custom_enums', args=(cfield.id,))
        )

    def test_add_enum_values__forbidden(self):
        self.login_as_standard()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )
        self.assertGET403(
            reverse('creme_config__add_custom_enums', args=(cfield.id,))
        )

    def test_add_enum_values__deleted(self):
        """Field is deleted."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
            is_deleted=True,
        )
        self.assertGET409(
            reverse('creme_config__add_custom_enums', args=(cfield.id,))
        )

    def test_add_enum_value(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        ct = ContentType.objects.get_for_model(FakeContact)
        create_cfield = partial(
            CustomField.objects.create,
            content_type=ct,
            field_type=CustomField.ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')
        cfield2 = create_cfield(name='Countries')

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        create_evalue(value='C', order=2)
        create_evalue(value='ABC', order=4)
        create_evalue(value='Java', order=0)
        # Should be ignored (as duplicate, for ordering)
        create_evalue(value='Haskell', custom_field=cfield2, order=8)

        url = reverse('creme_config__add_custom_enum', args=(cfield1.id,))
        response = self.assertGET200(url)
        self.assertEqual(
            _('Add this new choice'),
            response.context.get('submit_label'),
        )

        response = self.client.post(url, data={'choice': 'Haskell'})
        self.assertNoFormError(response)

        # evalues = CustomFieldEnumValue.objects.filter(custom_field=cfield1).order_by('id')
        evalues = CustomFieldEnumValue.objects.filter(custom_field=cfield1)
        self.assertListEqual(
            [('C', 2), ('ABC', 4), ('Java', 0), ('Haskell', 5)],
            [(cfev.value, cfev.order) for cfev in evalues],
        )
        # self.assertWidgetResponse(response, evalues[3]) TODO ?
        created_evalue = evalues[3]
        self.assertDictEqual(
            {
                'added': [[created_evalue.id, str(created_evalue)]],
                'value': created_evalue.id,
            },
            response.json()
        )

    def test_add_enum_value_no_existing_choice(self):
        self.login_as_root()

        ct = ContentType.objects.get_for_model(FakeContact)
        create_cfield = partial(
            CustomField.objects.create,
            content_type=ct,
            field_type=CustomField.ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')

        self.assertNoFormError(self.client.post(
            reverse('creme_config__add_custom_enum', args=(cfield1.id,)),
            data={'choice': 'Haskell'},
        ))

        evalues = CustomFieldEnumValue.objects.filter(custom_field=cfield1)
        self.assertListEqual(
            [('Haskell', 1)],
            [(cfev.value, cfev.order) for cfev in evalues],
        )

    def test_add_enum_value__duplicated_choice(self):
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval01 = create_evalue(value='C')
        create_evalue(value='Java')

        response = self.assertPOST200(
            reverse('creme_config__add_custom_enum', args=(cfield.id,)),
            data={'choice': eval01.value},
        )
        self.assertFormError(
            self.get_form_or_fail(response),
            field='choice',
            errors=_('The choice «{}» is duplicated.').format(eval01.value),
        )

    def test_add_enum_value__bad_type(self):
        """Not Enum type => error."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.STR,
        )
        self.assertGET409(
            reverse('creme_config__add_custom_enum', args=(cfield.id,))
        )

    def test_add_enum_value__forbidden(self):
        self.login_as_standard()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )
        self.assertGET403(
            reverse('creme_config__add_custom_enum', args=(cfield.id,))
        )

    def test_add_enum_value__deleted(self):
        """The field is deleted."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
            is_deleted=True,
        )
        self.assertContains(
            self.client.get(
                reverse('creme_config__add_custom_enum', args=(cfield.id,))
            ),
            _('This custom field is deleted.'),
            status_code=409,
        )

    def test_edit_enum_value(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
            name='Programming languages',
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval1 = create_evalue(value='C')
        eval2 = create_evalue(value='ABC')
        eval3 = create_evalue(value='Java')

        url = reverse('creme_config__edit_custom_enum', args=(eval2.id,))
        self.assertGET200(url)

        value = 'Python'
        response = self.client.post(url, data={'value': value})
        self.assertNoFormError(response)

        self.assertListEqual(
            [eval1.value, value, eval3.value],
            [
                cfev.value
                for cfev in CustomFieldEnumValue.objects
                                                .filter(custom_field=cfield)
                                                .order_by('id')
            ],
        )

    def test_edit_enum_value__forbidden(self):
        self.login_as_standard()  # admin_4_apps=('creme_core',)

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
            name='Programming languages',
        )
        evalue = CustomFieldEnumValue.objects.create(custom_field=cfield, value='A')
        self.assertGET403(
            reverse('creme_config__edit_custom_enum', args=(evalue.id,))
        )

    def test_edit_enum_value__deleted(self):
        """Field is deleted."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
            name='Programming languages',
            is_deleted=True,
        )
        evalue = CustomFieldEnumValue.objects.create(custom_field=cfield, value='A')
        self.assertContains(
            self.client.get(
                reverse('creme_config__edit_custom_enum', args=(evalue.id,))
            ),
            _('This custom field is deleted.'),
            status_code=409,
        )

    def test_reorder_enum_value(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        ct = ContentType.objects.get_for_model(FakeContact)
        create_cfield = partial(
            CustomField.objects.create,
            content_type=ct,
            field_type=CustomField.ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')
        cfield2 = create_cfield(name='OS')

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        evalue11 = create_evalue(value='C',    order=1)
        evalue12 = create_evalue(value='ABC',  order=2)
        evalue13 = create_evalue(value='Java', order=3)
        evalue21 = create_evalue(value='Haiku',   custom_field=cfield2, order=1)
        evalue22 = create_evalue(value='Contiki', custom_field=cfield2, order=2)

        url = reverse('creme_config__reorder_custom_enum', args=(evalue11.id,))
        data = {'target': 3}
        self.assertGET405(url, data=data)

        self.assertPOST200(url, data=data)
        self.assertEqual(3, self.refresh(evalue11).order)
        self.assertEqual(1, self.refresh(evalue12).order)
        self.assertEqual(2, self.refresh(evalue13).order)
        self.assertEqual(1, self.refresh(evalue21).order)
        self.assertEqual(2, self.refresh(evalue22).order)

    def test_reorder_enum_value__forbidden(self):
        self.login_as_standard()  # admin_4_apps=('creme_core',)

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
            name='Programming languages',
        )
        evalue = CustomFieldEnumValue.objects.create(custom_field=cfield, value='A')
        self.assertPOST403(
            reverse('creme_config__reorder_custom_enum', args=(evalue.id,)),
            data={'target': 2},
        )

    def test_delete_enum_value__not_used(self):
        """ENUM not used."""
        user = self.login_as_standard(admin_4_apps=('creme_core',))

        self.assertIsNone(DeletionCommand.objects.first())

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        create_evalue(value='C')
        eval2 = create_evalue(value='bash')
        create_evalue(value='sh')

        url = reverse('creme_config__delete_custom_enum', args=(eval2.id,))
        response = self.assertGET200(url)
        self.assertTemplateUsed(
            response,
            'creme_core/generics/blockform/delete-popup.html'
        )

        context = response.context
        self.assertEqual(
            _('Replace & delete «{object}»').format(object=eval2.value),
            context.get('title'),
        )
        self.assertEqual(_('Delete the choice'), context.get('submit_label'))

        with self.assertNoException():
            fields = context['form'].fields
            info = fields['info']

        self.assertFalse(info.required)
        self.assertNotIn('to_choice', fields)

        response = self.client.post(url)
        self.assertNoFormError(response)
        self.assertTemplateUsed(response, 'creme_config/deletion-job-popup.html')

        dcom = self.get_deletion_command_or_fail(CustomFieldEnumValue)
        self.assertEqual(eval2,       dcom.instance_to_delete)
        self.assertEqual(eval2.value, dcom.deleted_repr)
        self.assertFalse(dcom.replacers)
        self.assertEqual(0, dcom.total_count)
        self.assertEqual(0, dcom.updated_count)

        job = dcom.job
        self.assertEqual(deletor_type.id, job.type_id)
        self.assertEqual(user, job.user)

        deletor_type.execute(job)
        self.assertDoesNotExist(eval2)

    def test_delete_enum_value__replacing(self):
        """ENUM used + replacing."""
        user = self.login_as_root_and_get()

        create_cfield = partial(
            CustomField.objects.create,
            content_type=FakeContact,
            field_type=CustomField.ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')
        cfield2 = create_cfield(name='OS')

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        eval1_1 = create_evalue(value='C')
        eval1_2 = create_evalue(value='C99')
        eval1_3 = create_evalue(value='lisp')
        eval2_1 = create_evalue(value='Linux', custom_field=cfield2)

        create_contact = partial(FakeContact.objects.create, user=user)
        linus   = create_contact(first_name='Linus',   last_name='Torvalds')
        richard = create_contact(first_name='Richard', last_name='Stallman')

        create_enum = partial(CustomFieldEnum.objects.create, custom_field=cfield1)
        enum1 = create_enum(entity=linus, value=eval1_2)
        enum2 = create_enum(entity=richard, value=eval1_3)

        url = reverse('creme_config__delete_custom_enum', args=(eval1_2.id,))
        response = self.assertGET200(url)

        with self.assertNoException():
            fields = response.context['form'].fields
            choices = [*fields['to_choice'].choices]

        self.assertNotIn('info', fields)

        # self.assertInChoices(value='',         label='---------',    choices=choices)
        self.assertInChoices(value='', label=_('- Select an option -'), choices=choices)
        self.assertInChoices(value=eval1_1.id, label=eval1_1.value, choices=choices)
        self.assertInChoices(value=eval1_3.id, label=eval1_3.value, choices=choices)
        self.assertNotInChoices(value=eval1_2.id, choices=choices)
        self.assertNotInChoices(value=eval2_1.id, choices=choices)

        response = self.client.post(url, data={'to_choice': eval1_1.id})
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(CustomFieldEnumValue)
        self.assertEqual(eval1_2, dcom.instance_to_delete)
        self.assertListEqual(
            [('fixed_value', CustomFieldEnum, 'value', eval1_1)],
            [
                (r.type_id, r.model_field.model, r.model_field.name, r.get_value())
                for r in dcom.replacers
            ],
        )
        self.assertEqual(1, dcom.total_count)
        self.assertEqual(0, dcom.updated_count)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(eval1_2)

        self.assertEqual(eval1_3, self.refresh(enum2).value)
        self.assertEqual(eval1_1, self.refresh(enum1).value)

    def test_delete_enum_value__replacing_with_null(self):
        """ENUM used + replacing by NULL."""
        user = self.login_as_root_and_get()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.ENUM,
            name='Programming languages',
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval1_1 = create_evalue(value='C')
        create_evalue(value='lisp')

        linus = FakeContact.objects.create(user=user, first_name='Linus', last_name='Torvalds')

        enum1 = CustomFieldEnum.objects.create(
            entity=linus, custom_field=cfield, value=eval1_1,
        )

        response = self.client.post(
            reverse('creme_config__delete_custom_enum', args=(eval1_1.id,)),
            # data={'to_choice': eval1_02.id}
        )
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(CustomFieldEnumValue)
        self.assertFalse(dcom.replacers)
        self.assertEqual(1, dcom.total_count)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(eval1_1)
        self.assertDoesNotExist(enum1)

    def test_delete_enum_value__forbidden(self):
        self.login_as_standard()  # admin_4_apps=('creme_core',)

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        create_evalue(value='C')
        eval2 = create_evalue(value='bash')

        self.assertGET403(
            reverse('creme_config__delete_custom_enum', args=(eval2.id,))
        )

    def test_delete_enum_value__uniqueness(self):
        user = self.login_as_root_and_get()
        self.assertFalse(DeletionCommand.objects.first())

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval1 = create_evalue(value='C')
        eval2 = create_evalue(value='C89')
        create_evalue(value='Java')

        job1 = Job.objects.create(type_id=deletor_type.id, user=user)
        job2 = Job.objects.create(type_id=deletor_type.id, user=user)
        self.assertEqual(Job.STATUS_WAIT, job1.status)

        get_ct = ContentType.objects.get_for_model
        self.assertLess(get_ct(CremeEntity).id, get_ct(CustomFieldEnumValue).id)

        dcom1 = DeletionCommand.objects.create(
            job=job2,
            instance_to_delete=CremeEntity.objects.create(user=user),
        )
        dcom2 = DeletionCommand.objects.create(
            job=job1,
            instance_to_delete=eval1,
        )

        url = reverse('creme_config__delete_custom_enum', args=(eval2.id,))
        msg = _('A deletion process for a choice already exists.')
        self.assertContains(self.client.get(url), msg, status_code=409)

        # ---
        job1.status = Job.STATUS_ERROR
        job1.save()
        self.assertContains(self.client.get(url), msg, status_code=409)

        # ---
        job1.status = Job.STATUS_OK
        job1.save()
        response = self.assertGET200(url)
        self.assertIn('form', response.context)
        self.assertDoesNotExist(job1)
        self.assertDoesNotExist(dcom2)
        self.assertStillExists(dcom1)

    def test_delete_enum_value__deleted(self):
        """Field is deleted."""
        self.login_as_root()

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.ENUM,
            is_deleted=True,
        )
        evalue = CustomFieldEnumValue.objects.create(custom_field=cfield, value='bash')
        self.assertGET409(
            reverse('creme_config__delete_custom_enum', args=(evalue.id,))
        )

    def test_delete_enum_value__soft_referenced__efilters(self):
        self.login_as_root()

        create_cfield = partial(CustomField.objects.create, content_type=FakeContact)
        cfield1 = create_cfield(name='Programming languages', field_type=CustomField.ENUM)
        cfield2 = create_cfield(name='Extra info',            field_type=CustomField.STR)

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        eval1 = create_evalue(value='C')
        eval2 = create_evalue(value='bash')

        sector = FakeSector.objects.create(title='Colliding', uuid=eval1.uuid)

        efilter1 = EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion1',
            name='C developers',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [
                condition_handler.CustomFieldConditionHandler.build_condition(
                    custom_field=cfield1,
                    operator=operators.EqualsOperator,
                    values=[eval1.id],
                    filter_type=EF_CREDENTIALS,
                ),
            ],
            check_cycles=False, check_privacy=False,
        )
        efilter2 = EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion2',
            name='C developers (regular)',
            entity_type=FakeContact,
            # filter_type=EF_REGULAR,
        ).set_conditions(
            [
                condition_handler.CustomFieldConditionHandler.build_condition(
                    custom_field=cfield1,
                    operator=operators.EqualsOperator,
                    values=[eval1.id],
                ),
            ],
            check_cycles=False, check_privacy=False,
        )
        efilter3 = EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion3',
            name='Not C developers',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [
                condition_handler.CustomFieldConditionHandler.build_condition(
                    custom_field=cfield1,
                    operator=operators.EqualsNotOperator,
                    values=[eval1.id],
                    filter_type=EF_CREDENTIALS,
                ),
            ],
            check_cycles=False, check_privacy=False,
        )
        EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion4',
            name='Other ignored filter',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [
                condition_handler.CustomFieldConditionHandler.build_condition(
                    custom_field=cfield1,
                    operator=operators.EqualsOperator,
                    values=[eval2.id],  # <===
                    filter_type=EF_CREDENTIALS,
                ),
                condition_handler.RegularFieldConditionHandler.build_condition(   # <===
                    model=FakeContact,
                    operator=operators.EqualsOperator,
                    field_name='sector',
                    values=[str(sector.uuid)],
                    filter_type=EF_CREDENTIALS,
                ),
                condition_handler.CustomFieldConditionHandler.build_condition(
                    custom_field=cfield2,  # <===
                    operator=operators.EqualsOperator,
                    values=[str(eval1.uuid)],
                    filter_type=EF_CREDENTIALS,
                ),
            ],
            check_cycles=False, check_privacy=False,
        )

        # self.assertContains(
        #     self.client.get(reverse('creme_config__delete_custom_enum', args=(eval1.id,))),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'credentials filters: {filters}'
        #     ).format(
        #         item=eval1.value,
        #         filters=f'{efilter1.name}, {efilter3.name}',
        #     ),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            reverse('creme_config__delete_custom_enum', args=(eval1.id,)),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model=_('Choice of custom field')),
            dependencies=[efilter1, efilter2, efilter3],
        )

    def test_delete_enum_value__soft_referenced__workflows(self):
        self.login_as_root()

        create_cfield = partial(CustomField.objects.create, content_type=FakeContact)
        cfield1 = create_cfield(name='Programming languages', field_type=CustomField.ENUM)
        cfield2 = create_cfield(name='Extra info',            field_type=CustomField.STR)

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        eval1 = create_evalue(value='C')
        eval2 = create_evalue(value='bash')

        sector = FakeSector.objects.create(title='Colliding', uuid=eval1.uuid)

        wf1 = Workflow.objects.create(
            title='My blocking WF #1',
            content_type=FakeContact,
            trigger=workflows.EntityCreationTrigger(model=FakeContact),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=FakeContact),
                conditions=[
                    condition_handler.CustomFieldConditionHandler.build_condition(
                        custom_field=cfield1,
                        operator=operators.EqualsOperator,
                        values=[eval1.id],
                    ),
                ],
            ),
        )
        Workflow.objects.create(
            title='Not blocking WF',
            content_type=FakeContact,
            trigger=workflows.EntityCreationTrigger(model=FakeContact),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=FakeContact),
                conditions=[
                    condition_handler.CustomFieldConditionHandler.build_condition(
                        custom_field=cfield1,
                        operator=operators.EqualsOperator,
                        values=[eval2.id],  # <===
                    ),
                    condition_handler.RegularFieldConditionHandler.build_condition(   # <===
                        model=FakeContact,
                        operator=operators.EqualsOperator,
                        field_name='sector',
                        values=[str(sector.uuid)],
                    ),
                    condition_handler.CustomFieldConditionHandler.build_condition(
                        custom_field=cfield2,  # <===
                        operator=operators.EqualsOperator,
                        values=[str(eval1.uuid)],
                        filter_type=EF_CREDENTIALS,
                    ),
                ],
            ),
        )
        wf3 = Workflow.objects.create(
            title='My blocking WF #2',
            content_type=FakeContact,
            trigger=workflows.EntityCreationTrigger(model=FakeContact),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=FakeContact),
                conditions=[
                    condition_handler.CustomFieldConditionHandler.build_condition(
                        custom_field=cfield1,
                        operator=operators.EqualsNotOperator,
                        values=[eval1.id],
                    ),
                ],
            ),
        )

        # self.assertContains(
        #     self.client.get(reverse('creme_config__delete_custom_enum', args=(eval1.id,))),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'Workflows (in conditions): {workflows}'
        #     ).format(
        #         item=eval1.value,
        #         workflows=f'{wf1.title}, {wf3.title}',
        #     ),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            reverse('creme_config__delete_custom_enum', args=(eval1.id,)),
            HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model=_('Choice of custom field')),
            dependencies=[wf1, wf3],
        )

    def test_delete_multi_enum__not_used(self):
        """MULTI_ENUM not used."""
        self.login_as_standard(admin_4_apps=('creme_core',))

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            name='Programming languages',
            field_type=CustomField.MULTI_ENUM,
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        create_evalue(value='C')
        eval2 = create_evalue(value='bash')
        create_evalue(value='sh')

        url = reverse('creme_config__delete_custom_enum', args=(eval2.id,))
        response = self.assertGET200(url)

        with self.assertNoException():
            fields = response.context['form'].fields
            info = fields['info']

        self.assertFalse(info.required)
        self.assertNotIn('to_choice', fields)

        response = self.client.post(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(CustomFieldEnumValue)
        self.assertEqual(eval2,       dcom.instance_to_delete)
        self.assertEqual(eval2.value, dcom.deleted_repr)
        self.assertFalse(dcom.replacers)
        self.assertEqual(0, dcom.total_count)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(eval2)

    def test_delete_multi_enum__replacing(self):
        """MULTI_ENUM used + replacing."""
        user = self.login_as_root_and_get()

        create_cfield = partial(
            CustomField.objects.create,
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
        )
        cfield1 = create_cfield(name='Programming languages')
        cfield2 = create_cfield(name='OS')

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield1)
        eval1_1 = create_evalue(value='C')
        eval1_2 = create_evalue(value='C99')
        eval1_3 = create_evalue(value='lisp')
        eval2_1 = create_evalue(value='Linux', custom_field=cfield2)

        create_contact = partial(FakeContact.objects.create, user=user)
        linus   = create_contact(first_name='Linus',   last_name='Torvalds')
        richard = create_contact(first_name='Richard', last_name='Stallman')
        john    = create_contact(first_name='John',    last_name='Carmack')

        cf_memum = partial(CustomFieldMultiEnum, custom_field=cfield1)
        cf_memum(entity=linus).set_value_n_save([eval1_2])
        cf_memum(entity=richard).set_value_n_save([eval1_1, eval1_3])
        cf_memum(entity=john).set_value_n_save([eval1_2, eval1_1])  # Beware of duplicates

        url = reverse('creme_config__delete_custom_enum', args=(eval1_2.id,))
        response = self.assertGET200(url)

        with self.assertNoException():
            fields = response.context['form'].fields
            choices = [*fields['to_choice'].choices]

        self.assertNotIn('info', fields)

        # self.assertInChoices(value='', label='---------', choices=choices)
        self.assertInChoices(value='', label=_('- Select an option -'), choices=choices)
        self.assertInChoices(value=eval1_1.id, label=eval1_1.value, choices=choices)
        self.assertInChoices(value=eval1_3.id, label=eval1_3.value, choices=choices)
        self.assertNotInChoices(value=eval1_2.id, choices=choices)
        self.assertNotInChoices(value=eval2_1.id, choices=choices)

        response = self.client.post(url, data={'to_choice': eval1_1.id})
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(CustomFieldEnumValue)
        self.assertEqual(eval1_2, dcom.instance_to_delete)
        self.assertListEqual(
            [('fixed_value', CustomFieldMultiEnum, 'value', eval1_1)],
            [
                (r.type_id, r.model_field.model, r.model_field.name, r.get_value())
                for r in dcom.replacers
            ],
        )
        self.assertEqual(2, dcom.total_count)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(eval1_2)

        self.assertCountEqual(
            [eval1_1, eval1_3],
            [*self.refresh(richard).get_custom_value(cfield1).get_enumvalues()],
        )
        self.assertCountEqual(
            [eval1_1],
            [*self.refresh(linus).get_custom_value(cfield1).get_enumvalues()],
        )
        self.assertCountEqual(
            [eval1_1],
            [*self.refresh(john).get_custom_value(cfield1).get_enumvalues()],
        )

    def test_reload_enum_brick(self):
        self.login_as_standard(admin_4_apps=('creme_core',))

        cfield = CustomField.objects.create(
            content_type=FakeContact,
            field_type=CustomField.MULTI_ENUM,
            name='Programming languages',
        )

        create_evalue = partial(CustomFieldEnumValue.objects.create, custom_field=cfield)
        eval1 = create_evalue(value='C')
        eval2 = create_evalue(value='ABC')
        eval3 = create_evalue(value='Java')

        response = self.assertGET200(
            reverse('creme_config__reload_custom_enum_brick', args=(cfield.id,))
        )

        results = response.json()
        self.assertIsList(results, length=1)

        result = results[0]
        self.assertIsList(result, length=2)

        brick_id = bricks.CustomEnumsBrick.id
        self.assertEqual(brick_id, result[0])
        brick_node = self.get_brick_node(self.get_html_tree(result[1]), brick_id)

        buttons_node = self.get_brick_header_buttons(brick_node)
        self.assertBrickHeaderHasButton(
            buttons_node=buttons_node,
            url=reverse('creme_config__add_custom_enums', args=(cfield.id,)),
            label=_('New choices'),
        )

        # values = {node.text for node in brick_node.findall('.//td')}
        values = {node.text for node in brick_node.find_all('td')}
        self.assertIn(eval1.value, values)
        self.assertIn(eval2.value, values)
        self.assertIn(eval3.value, values)

    # TODO: if portal is restricted
    # def test_reload_enum_brick__forbidden(self):
    #     self.login_as_standard()  # admin_4_apps=('creme_core',)
    #
    #     cfield = CustomField.objects.create(
    #         content_type=FakeContact,
    #         field_type=CustomField.MULTI_ENUM,
    #         name='Programming languages',
    #     )
    #     self.assertGET403(
    #         reverse('creme_config__reload_custom_enum_brick', args=(cfield.id,))
    #     )
