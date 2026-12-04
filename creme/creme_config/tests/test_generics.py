from datetime import timedelta
from functools import partial

# from django.apps import apps
from django.db.models.deletion import PROTECT, SET_NULL
from django.forms import CharField
from django.urls import reverse
from django.utils.text import slugify
from django.utils.timezone import now
from django.utils.translation import gettext as _
from django.utils.translation import ngettext
from parameterized import parameterized

from creme.creme_core import workflows
from creme.creme_core.core.entity_filter import (
    EF_CREDENTIALS,
    condition_handler,
    operators,
)
from creme.creme_core.core.workflow import WorkflowConditions
from creme.creme_core.creme_jobs import deletor_type, reminder_type
from creme.creme_core.forms.widgets import Label
from creme.creme_core.models import (
    DeletionCommand,
    EntityFilter,
    FakeActivity,
    FakeActivityType,
    FakeCivility,
    FakeContact,
    FakeDocument,
    FakeDocumentCategory,
    FakeFolder,
    FakeFolderCategory,
    FakeImageCategory,
    FakeIngredient,
    FakeLegalForm,
    FakeOrganisation,
    FakePosition,
    FakeProduct,
    FakeProductType,
    FakeResource,
    FakeSector,
    FakeSkill,
    FakeTicket,
    FakeTicketPriority,
    FakeTicketStatus,
    FakeTraining,
    FieldsConfig,
    Job,
    JobResult,
    Workflow,
)
from creme.creme_core.models.history import TYPE_EDITION, HistoryLine
from creme.creme_core.tests.base import CremeTestCase, skipIfNotInstalled
from creme.creme_core.tests.fake_bricks import FakeAppPortalBrick
from creme.creme_core.tests.views import base as views_base
from creme.creme_core.utils.translation import smart_model_verbose_name

from ..bricks import GenericModelBrick, PropertyTypesBrick, SettingsBrick
from ..registry import config_registry


class GenericPortalsTestCase(views_base.BrickTestCaseMixin, CremeTestCase):
    def test_portals(self):
        self.login_as_standard(admin_4_apps=['creme_core'])

        response = self.assertGET200(
            reverse('creme_config__app_portal', args=('creme_core',))
        )
        self.assertTemplateUsed(response, 'creme_config/generics/app-portal.html')

        # self.assertGET404(
        self.assertGET403(
            reverse('creme_config__app_portal', args=('unexistingapp',))
        )

        response = self.assertGET200(
            reverse('creme_config__model_portal', args=('creme_core', 'fake_civility'))
        )
        self.assertTemplateUsed(response, 'creme_config/generics/model-portal.html')

        self.assertGET404(
            reverse('creme_config__model_portal', args=('creme_core', 'unexistingmodel'))
        )

    @skipIfNotInstalled('creme.persons')
    def test_portals__app_perm(self):
        self.login_as_standard(admin_4_apps=['persons'])

        self.assertGET200(
            reverse('creme_config__app_portal', args=('persons',))
        )
        self.assertGET200(
            reverse('creme_config__model_portal', args=('persons', 'civility'))
        )
        self.assertGET404(
            reverse('creme_config__model_portal', args=('persons', 'unexistingmodel'))
        )

    def test_portals__forbidden(self):
        self.login_as_standard()

        self.assertGET403(
            reverse('creme_config__app_portal', args=('creme_core',))
        )
        self.assertGET403(
            reverse('creme_config__model_portal', args=('creme_core', 'fake_civility'))
        )

    def test_reload_model_brick(self):
        self.login_as_standard(admin_4_apps=['creme_core'])

        response = self.assertGET200(
            reverse(
                'creme_config__reload_model_brick',
                args=('creme_core', 'fake_civility'),
            )
        )

        results = response.json()
        self.assertIsList(results, length=1)

        result = results[0]
        self.assertIsList(result, length=2)

        brick_id = GenericModelBrick.id
        self.assertEqual(brick_id, result[0])
        self.get_brick_node(self.get_html_tree(result[1]), brick_id)

    def test_reload_app_bricks(self):
        self.login_as_standard(admin_4_apps=['creme_core'])

        url = reverse('creme_config__reload_app_bricks', args=('creme_core',))
        self.assertGET404(url)
        self.assertGET404(url, data={'brick_id': PropertyTypesBrick.id})

        response = self.assertGET200(url, data={'brick_id': SettingsBrick.id})

        results = response.json()
        self.assertIsList(results, length=1)

        result = results[0]
        self.assertIsList(result, length=2)

        brick_id = SettingsBrick.id
        self.assertEqual(brick_id, result[0])
        self.get_brick_node(self.get_html_tree(result[1]), brick_id)

    def test_reload_app_bricks__custom_brick(self):
        self.login_as_root()

        response = self.assertGET200(
            reverse('creme_config__reload_app_bricks', args=('creme_core',)),
            data={'brick_id': FakeAppPortalBrick.id},
        )

        results = response.json()
        self.assertIsList(results, length=1)

        result = results[0]
        self.assertIsList(result, length=2)

        brick_id = FakeAppPortalBrick.id
        self.assertEqual(brick_id, result[0])
        self.get_brick_node(self.get_html_tree(result[1]), brick_id)


class GenericCreationTestCase(CremeTestCase):
    def assertWidgetResponse(self, response, instance):
        self.assertDictEqual(
            {
                'added': [[instance.id, str(instance)]],
                'value': instance.id
            },
            response.json(),
        )

    def test_simple(self):
        self.login_as_standard(admin_4_apps=['creme_core'])
        count = FakeCivility.objects.count()

        url = reverse('creme_config__create_instance', args=('creme_core', 'fake_civility'))
        response = self.assertGET200(url)
        self.assertTemplateUsed(response, 'creme_core/generics/form/add-popup.html')

        context = response.context
        self.assertEqual(_('Create'), context.get('title'))
        self.assertEqual(_('Save'),   context.get('submit_label'))

        title = 'Generalissime'
        shortcut = 'G.'
        self.assertNoFormError(
            self.client.post(url, data={'title': title, 'shortcut': shortcut})
        )
        self.assertEqual(count + 1, FakeCivility.objects.count())

        civility = self.get_object_or_fail(FakeCivility, title=title)
        self.assertEqual(shortcut, civility.shortcut)

        now_value = now()
        self.assertDatetimesAlmostEqual(civility.created, now_value)
        self.assertDatetimesAlmostEqual(civility.modified, now_value)
        self.assertIsNone(civility.disabled)

    def test_forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']
        self.assertGET403(reverse(
            'creme_config__create_instance', args=('creme_core', 'fake_civility')
        ))

    def test_order(self):
        self.login_as_root()
        count = FakeSector.objects.count()

        url = reverse('creme_config__create_instance', args=('creme_core', 'fake_sector'))
        context = self.assertGET200(url).context
        self.assertEqual(_('Create a sector'), context.get('title'))
        self.assertEqual(_('Save the sector'), context.get('submit_label'))

        title = 'Music'
        self.assertNoFormError(self.client.post(url, data={'title': title}))
        self.assertEqual(count + 1, FakeSector.objects.count())

        sector = self.get_object_or_fail(FakeSector, title=title, is_custom=True)
        self.assertEqual(count + 1, sector.order)  # order is set to max

        title = 'Music & movie'
        self.client.post(url, data={'title': title})
        sector = self.get_object_or_fail(FakeSector, title=title)
        self.assertEqual(count + 2, sector.order)  # order is set to max

    def test_disabled(self):
        """Disabled creation
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()
        self.assertGET409(
            reverse(
                'creme_config__create_instance',
                args=('creme_core', 'fake_position'),
            )
        )

    def test_custom_url(self):
        """Not vanilla-URL
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()
        self.assertGET409(
            reverse(
                'creme_config__create_instance',
                args=('creme_core', 'fake_legalform'),
            )
        )

    def test_from_widget(self):
        self.login_as_standard(admin_4_apps=['creme_core'])
        count = FakeCivility.objects.count()

        url = reverse(
            'creme_config__create_instance_from_widget',
            args=('creme_core', 'fake_civility'),
        )
        response1 = self.assertGET200(url)
        self.assertTemplateUsed(response1, 'creme_core/generics/form/add-popup.html')

        context = response1.context
        self.assertEqual(_('Create'), context.get('title'))
        self.assertEqual(_('Save'), context.get('submit_label'))

        # ---
        title = 'Generalissime'
        shortcut = 'G.'
        response2 = self.client.post(url, data={'title': title, 'shortcut': shortcut})
        self.assertNoFormError(response2)
        self.assertEqual(count + 1, FakeCivility.objects.count())

        civility = self.get_object_or_fail(FakeCivility, title=title)
        self.assertEqual(shortcut, civility.shortcut)
        self.assertWidgetResponse(response2, civility)

    def test_from_widget__forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']
        self.assertGET403(reverse(
            'creme_config__create_instance_from_widget',
            args=('creme_core', 'fake_civility'),
        ))

    def test_from_widget__order(self):
        self.login_as_root()
        count = FakeSector.objects.count()

        url = reverse(
            'creme_config__create_instance_from_widget',
            args=('creme_core', 'fake_sector'),
        )
        context = self.assertGET200(url).context

        self.assertEqual(_('Create a sector'), context.get('title'))
        self.assertEqual(_('Save the sector'), context.get('submit_label'))

        # ---
        title = 'Music'
        response = self.client.post(url, data={'title': title})
        self.assertNoFormError(response)
        self.assertEqual(count + 1, FakeSector.objects.count())

        sector = self.get_object_or_fail(FakeSector, title=title, is_custom=True)
        self.assertEqual(count + 1, sector.order)  # order is set to max
        self.assertWidgetResponse(response, sector)

        title = 'Music & movie'
        response = self.client.post(url, data={'title': title})
        sector = self.get_object_or_fail(FakeSector, title=title)
        self.assertEqual(count + 2, sector.order)  # order is set to max
        self.assertWidgetResponse(response, sector)


class GenericEditionTestCase(CremeTestCase):
    def test_simple(self):
        self.login_as_standard(admin_4_apps=['creme_core'])

        title = 'herr'
        shortcut = 'H.'
        civ = FakeCivility.objects.create(title=title, shortcut=shortcut)

        old_date = self.create_datetime(year=2020, month=1, day=1)
        FakeCivility.objects.filter(id=civ.id).update(created=old_date, modified=old_date)

        url = reverse(
            'creme_config__edit_instance',
            args=('creme_core', 'fake_civility', civ.id,),
        )
        response = self.assertGET200(url)
        self.assertTemplateUsed(response, 'creme_core/generics/form/edit-popup.html')
        self.assertEqual(
            _('Edit «{object}»').format(object=civ),
            response.context.get('title'),
        )

        title = title.title()
        self.assertNoFormError(self.client.post(
            url, data={'title': title, 'shortcut': shortcut},
        ))

        civ = self.refresh(civ)
        self.assertEqual(title,    civ.title)
        self.assertEqual(shortcut, civ.shortcut)
        self.assertEqual(old_date, civ.created)
        self.assertDatetimesAlmostEqual(civ.modified, now())

    def test_forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']
        civ = FakeCivility.objects.create(title='herr', shortcut='H.')
        self.assertGET403(reverse(
            'creme_config__edit_instance',
            args=('creme_core', 'fake_civility', civ.id,),
        ))

    def test_order_no_changed(self):
        self.login_as_root()

        count = FakeSector.objects.count()
        sector = FakeSector.objects.create(title='music', order=count + 1)

        url = reverse(
            'creme_config__edit_instance',
            args=('creme_core', 'fake_sector', sector.id,),
        )
        self.assertGET200(url)

        title = sector.title.title()
        self.assertNoFormError(self.client.post(url, data={'title': title}))

        new_sector = self.refresh(sector)
        self.assertEqual(title,        new_sector.title)
        self.assertEqual(sector.order, new_sector.order)

    def test_disabled(self):
        """Edition disabled
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()

        lf = FakeLegalForm.objects.create(title='Foundation')
        self.assertGET409(
            reverse(
                'creme_config__edit_instance',
                args=('creme_core', 'fake_legalform', lf.id,)
            )
        )

    def test_custom_url(self):
        """Not vanilla-URL
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()
        position = FakePosition.objects.first()

        self.assertGET409(
            reverse(
                'creme_config__edit_instance',
                args=('creme_core', 'fake_position', position.id),
            )
        )

    def test_deletion_in_progress(self):
        user = self.login_as_root_and_get()
        sector1 = FakeSector.objects.create(title='music')

        DeletionCommand.objects.create(
            content_type=FakeSector,
            job=Job.objects.create(type_id=deletor_type.id, user=user),
            pk_to_delete=str(sector1.pk),
            deleted_repr=str(sector1),
        )

        response = self.assertGET409(reverse(
            'creme_config__edit_instance',
            args=('creme_core', 'fake_sector', sector1.id),
        ))
        self.assertContains(
            response,
            text=_('This object is being deleted.'),
            status_code=409,
        )

        # ---
        sector2 = FakeSector.objects.create(title='Hokage')
        self.assertGET200(
            reverse(
                'creme_config__edit_instance',
                args=('creme_core', 'fake_sector', sector2.pk),
            ),
        )


class GenericDisablingTestCase(CremeTestCase):
    def test_on(self):
        self.login_as_standard(admin_4_apps=['creme_core'])

        pos = FakePosition.objects.create(title='Kunoichi')
        self.assertIsNone(pos.disabled)

        url = reverse(
            'creme_config__disable_instance',
            args=('creme_core', 'fake_position', pos.pk),
        )
        data = {'action': 'disable'}
        self.assertGET405(url, data=data)
        self.assertPOST200(url, data=data)

        pos = self.refresh(pos)
        self.assertDatetimesAlmostEqual(pos.disabled, now())

        # ---
        disabled = pos.disabled - timedelta(days=1)
        pos.disabled = disabled
        pos.save()
        self.assertPOST200(url, data=data)
        self.assertDatetimesAlmostEqual(disabled, self.refresh(pos).disabled)

        # ---
        self.assertPOST404(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_position', self.UNUSED_PK),
            ),
            data=data,
        )

    def test_on__forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']
        pos = FakePosition.objects.create(title='Kunoichi')
        self.assertPOST403(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_position', pos.pk),
            ),
            data={'action': 'disable'},
        )

    def test_off(self):
        self.login_as_root()

        pos = FakePosition.objects.create(title='Kunoichi', disabled=now())
        url = reverse(
            'creme_config__disable_instance',
            args=('creme_core', 'fake_position', pos.pk),
        )
        self.assertPOST200(url, data={'action': 'enable'})
        pos = self.refresh(pos)
        self.assertIsNone(pos.disabled)

        # Bad action
        self.assertPOST404(url, data={'action': 'invalid'})

    def test_off__deletion_in_progress(self):
        user = self.login_as_root_and_get()
        pos1 = FakePosition.objects.create(title='Kunoichi', disabled=now())

        DeletionCommand.objects.create(
            content_type=FakePosition,
            job=Job.objects.create(type_id=deletor_type.id, user=user),
            pk_to_delete=str(pos1.pk),
            deleted_repr=str(pos1),
        )

        response = self.assertPOST409(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_position', pos1.pk),
            ),
            data={'action': 'enable'},
        )
        self.assertContains(
            response,
            text=_('This object is being deleted.'),
            status_code=409,
        )

        # ---
        pos2 = FakePosition.objects.create(title='Hokage', disabled=now())

        # NB: should not stop the deletion
        sector = FakeSector.objects.get_or_create(
            pk=pos2.pk, defaults={'title': 'Annoying sector'},
        )[0]
        DeletionCommand.objects.create(
            content_type=FakeSector,
            job=Job.objects.create(type_id=deletor_type.id, user=user),
            pk_to_delete=str(sector.pk),
            deleted_repr=str(sector),
        )

        self.assertPOST200(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_position', pos2.pk),
            ),
            data={'action': 'enable'},
        )

    def test_custom_url(self):
        self.login_as_root()
        cat = FakeFolderCategory.objects.create(name='Pix')
        response = self.client.post(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_foldercat', cat.id),
            ),
            data={'action': 'disable'},
        )
        self.assertContains(
            response,
            text='This model does not use this disabling view.',
            status_code=409,
        )

    def test_disabled(self):
        self.login_as_root()
        cat = FakeImageCategory.objects.create(name='Selfie')
        response = self.client.post(
            reverse(
                'creme_config__disable_instance',
                args=('creme_core', 'fake_img_cat', cat.id),
            ),
            data={'action': 'disable'},
        )
        self.assertContains(
            response,
            text=_('Disabling is not possible for this instance.'),
            status_code=409,
        )

    def test_invalid_model(self):
        self.login_as_root()
        # instance = FakeDocumentCategory.objects.create(name='Book')
        instance = FakeTraining.objects.create(name='Book')
        self.assertHasNoAttr(instance, 'disabled')

        url = reverse(
            'creme_config__disable_instance',
            # args=('creme_core', 'fake_documentcat', instance.id),
            args=('creme_core', 'fake_training', instance.id),
        )
        self.assertPOST409(url, data={'action': 'disable'})


class GenericDeletionTestCase(views_base.DeletionTestCaseMixin, CremeTestCase):
    def assertReplacersEqual(self, expected, dcom):
        # NB: works well on for FixedValueReplacer ??
        self.assertListEqual(
            expected,
            [
                (r.type_id, r.model_field.model, r.model_field.name, r.get_value())
                for r in dcom.replacers
            ],
        )

    @staticmethod
    def _build_url(obj):
        name = config_registry.get_app_registry(
            'creme_core'
        ).get_model_conf(type(obj)).model_name

        return reverse(
            'creme_config__delete_instance',
            args=('creme_core', name, obj.id),
        )

    def test_set_null(self):
        """on_delete=SET_NULL."""
        user = self.login_as_standard(admin_4_apps=['creme_core'])
        self.assertIsNone(DeletionCommand.objects.first())

        pos2del = FakePosition.objects.create(title='Kunoichi')
        self.assertIsNone(pos2del.disabled)

        url = self._build_url(pos2del)
        fname = 'replace_creme_core__fakecontact_position'

        # No related entity ---
        get_response1 = self.assertGET200(url)

        context = get_response1.context
        self.assertEqual(
            _('Replace & delete «{object}»').format(object=pos2del),
            context.get('title'),
        )

        with self.assertNoException():
            replace_field = context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        self.assertEqual(
            '{} - {}'.format('Test Contact', _('Position')),
            replace_field.label,
        )
        self.assertEqual(
            _('OK: no instance of «{model}» have to be updated.').format(
                model=smart_model_verbose_name(model=FakeContact, count=0),
            ),
            replace_field.initial,
        )

        # One related entity ---
        create_contact = partial(FakeContact.objects.create, user=user, position=pos2del)
        contact1 = create_contact(last_name='Hattori', first_name='Tomoe')

        get_response2 = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be emptied).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be emptied).',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeContact, count=1),
                instance=pos2del,
            ),
            self.get_form_or_fail(get_response2).fields[fname].initial
        )

        # Two related entity ---
        contact2 = create_contact(last_name='Hattori', first_name='Hanzo')

        get_response3 = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be emptied).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be emptied).',
                2
            ).format(
                count=2,
                model=smart_model_verbose_name(model=FakeContact, count=2),
                instance=pos2del,
            ),
            self.get_form_or_fail(get_response3).fields[fname].initial,
        )

        # POST ---
        self.assertNoFormError(self.client.post(url))

        pos2del = self.assertStillExists(pos2del)
        self.assertDatetimesAlmostEqual(pos2del.disabled, now())

        dcom = self.get_deletion_command_or_fail(FakePosition)
        self.assertEqual(pos2del,       dcom.instance_to_delete)
        self.assertEqual(pos2del.title, dcom.deleted_repr)
        self.assertReplacersEqual(
            [('fixed_value', FakeContact, 'position', None)],
            dcom,
        )
        self.assertEqual(2, dcom.total_count)
        self.assertEqual(0, dcom.updated_count)

        job = dcom.job
        self.assertEqual(deletor_type.id, job.type_id)
        self.assertEqual(user, job.user)
        self.assertListEqual(
            [
                _('Deleting «{object}» ({model})').format(
                    object=pos2del.title, model='Test People position',
                ),
                _('Empty «{model} - {field}»').format(
                    model='Test Contact',
                    field=_('Position'),
                ),
            ],
            deletor_type.get_description(job),
        )

        deletor_type.execute(job)
        self.assertDoesNotExist(pos2del)
        self.assertIsNone(self.refresh(contact1).position)
        self.assertIsNone(self.refresh(contact2).position)

    def test_set_null__forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']

        pos2del = FakePosition.objects.create(title='Kunoichi')
        self.assertGET403(self._build_url(pos2del))

    def test_replace_null(self):
        """on_delete=CREME_REPLACE_NULL."""
        user = self.login_as_root_and_get()
        self.assertIsNone(DeletionCommand.objects.first())

        civ1    = FakeCivility.objects.first()
        civ2del = FakeCivility.objects.create(title='Kun')
        contact = FakeContact.objects.create(
            user=user, civility=civ2del,
            last_name='Hattori', first_name='Hanzo',
        )

        url = self._build_url(civ2del)
        response = self.assertGET200(url)

        context = response.context
        self.assertEqual(
            _('Replace & delete «{object}»').format(object=civ2del),
            context.get('title'),
        )

        with self.assertNoException():
            replace_field = context['form'].fields['replace_creme_core__fakecontact_civility']
            choices = [*replace_field.choices]

        self.assertEqual(
            '{} - {}'.format('Test Contact', _('Civility')),
            replace_field.label,
        )

        # self.assertInChoices(value='',      label='---------', choices=choices)
        self.assertInChoices(value='', label=_('- Select an option -'), choices=choices)
        self.assertInChoices(value=civ1.id, label=str(civ1), choices=choices)
        self.assertNotInChoices(value=civ2del.id, choices=choices)

        response = self.client.post(url)
        self.assertNoFormError(response)
        self.assertStillExists(civ2del)

        dcom = self.get_deletion_command_or_fail(FakeCivility)
        self.assertEqual(str(civ2del.id), dcom.pk_to_delete)
        self.assertReplacersEqual(
            [('fixed_value', FakeContact, 'civility', None)],
            dcom,
        )
        self.assertEqual(1, dcom.total_count)

        job = dcom.job
        self.assertEqual(deletor_type.id, job.type_id)
        self.assertEqual(user, job.user)

        deletor_type.execute(job)
        self.assertDoesNotExist(civ2del)
        self.assertIsNone(self.refresh(contact).civility)

        job.delete()
        self.assertDoesNotExist(dcom)

    def test_not_custom(self):
        """Not custom instance."""
        self.login_as_root()
        sector = FakeSector.objects.create(title='Music', is_custom=False)
        url = self._build_url(sector)
        self.assertGET409(url)
        self.assertPOST409(url)
        self.assertStillExists(sector)

    def test_replace(self):
        """Several fields + replacement + limit_choices + on_delete=CREME_REPLACE."""
        user = self.login_as_root_and_get()
        create_sector = FakeSector.objects.create
        sector1 = create_sector(title='Bo')
        sector2 = create_sector(title='Blade')
        sector3 = create_sector(title='Sai')
        sector4 = create_sector(title='[INVALID]')  # Should not be proposed for Contacts
        sector2del = create_sector(title='Gun')

        create_contact = partial(FakeContact.objects.create, user=user, last_name='Turtle')
        contact1 = create_contact(first_name='Donatello', sector=sector1)
        contact2 = create_contact(first_name='Leonardo',  sector=sector2del)

        create_orga = partial(FakeOrganisation.objects.create, user=user)
        orga1 = create_orga(name='Turtles',   sector=sector1)
        orga2 = create_orga(name='Foot clan', sector=sector2del)

        url = self._build_url(sector2del)
        response = self.assertGET200(url)

        fname1 = 'replace_creme_core__fakecontact_sector'
        fname2 = 'replace_creme_core__fakeorganisation_sector'

        with self.assertNoException():
            fields = response.context['form'].fields
            replace_field1 = fields[fname1]
            replace_field2 = fields[fname2]
            choices1 = [*replace_field1.choices]
            choices2 = [*replace_field2.choices]

        # self.assertInChoices(value='',         label='---------',  choices=choices1)
        self.assertInChoices(value='', label=_('- Select an option -'),  choices=choices1)
        self.assertInChoices(value=sector1.id, label=str(sector1), choices=choices1)
        self.assertInChoices(value=sector2.id, label=str(sector2), choices=choices1)
        self.assertInChoices(value=sector3.id, label=str(sector3), choices=choices1)
        self.assertNotInChoices(value=sector2del.id, choices=choices1)
        self.assertNotInChoices(value=sector4.id,    choices=choices1)

        self.assertNotInChoices(value='', choices=choices2)
        self.assertInChoices(value=sector1.id, label=str(sector1), choices=choices2)
        self.assertInChoices(value=sector4.id, label=str(sector4), choices=choices2)
        self.assertNotInChoices(value=sector2del.id, choices=choices2)

        response = self.assertPOST200(
            url,
            data={
                fname1: sector2.id,
                fname2: sector3.id,
            },
        )
        self.assertNoFormError(response)
        self.assertStillExists(sector2del)

        job = self.get_object_or_fail(Job, type_id=deletor_type.id)
        dcom = self.get_object_or_fail(DeletionCommand, job=job)
        self.assertEqual(2, dcom.total_count)

        deletor_type.execute(job)
        self.assertDoesNotExist(sector2del)

        self.assertEqual(sector1.id, self.refresh(contact1).sector_id)
        self.assertEqual(sector2.id, self.refresh(contact2).sector_id)
        self.assertEqual(sector1.id, self.refresh(orga1).sector_id)
        self.assertEqual(sector3.id, self.refresh(orga2).sector_id)

    def test_cascade(self):
        """on_delete=CASCADE."""
        user = self.login_as_root_and_get()
        create_prod_type = FakeProductType.objects.create
        prodtype1    = create_prod_type(name='Weapon')
        prodtype2del = create_prod_type(name='Duplicated weapon')

        create_product = partial(FakeProduct.objects.create, user=user)
        prod1 = create_product(name='Katana', type=prodtype1)

        url = self._build_url(prodtype2del)

        # No entity will be deleted ---
        response = self.assertGET200(url)

        fname = 'replace_creme_core__fakeproduct_type'
        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        self.assertEqual(
            '{} - {}'.format('Test Product', _('Type')),
            replace_field.label,
        )
        self.assertEqual(
            _('OK: no instance of «{model}» have to be deleted.').format(
                model=smart_model_verbose_name(model=FakeProduct, count=0),
            ),
            replace_field.initial,
        )

        # One entity will be deleted ---
        prod2 = create_product(name='Shovel', type=prodtype2del)
        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» will be deleted.',
                'BEWARE: {count} instances of «{model}» will be deleted.',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeProduct, count=1),
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # Several entities will be deleted ---
        prod3 = create_product(name='Screwdriver', type=prodtype2del)
        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» will be deleted.',
                'BEWARE: {count} instances of «{model}» will be deleted.',
                2
            ).format(
                count=2,
                model=smart_model_verbose_name(model=FakeProduct, count=2),
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeProductType)
        self.assertEqual(str(prodtype2del.id), dcom.pk_to_delete)
        self.assertEqual([], dcom.replacers)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(prodtype2del)

        self.assertStillExists(prod1)
        self.assertDoesNotExist(prod2)
        self.assertDoesNotExist(prod3)

    def test_protect__no_related(self):
        """on_delete=PROTECT + no related entity."""
        user = self.login_as_root_and_get()
        self.assertIs(
            FakeActivity._meta.get_field('type').remote_field.on_delete,
            PROTECT
        )

        atype = FakeActivityType.objects.first()
        atype2del = FakeActivityType.objects.create(name='Show')

        FakeActivity.objects.create(user=user, title='Comiket', type=atype)

        url = self._build_url(atype2del)
        response = self.assertGET200(url)

        fname = 'replace_creme_core__fakeactivity_type'
        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        message = _(
            'OK: there is no related instance of «{model}», the deletion can be done.'
        ).format(model=smart_model_verbose_name(model=FakeActivity, count=0))
        self.assertEqual(message, replace_field.initial)

        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeActivityType)
        self.assertEqual(str(atype2del.id), dcom.pk_to_delete)
        self.assertEqual([], dcom.replacers)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(atype2del)

    def test_protect__related(self):
        """on_delete=PROTECT + related entity."""
        user = self.login_as_root_and_get()
        atype = FakeActivityType.objects.create(name='Show')
        url = self._build_url(atype)
        fname = 'replace_creme_core__fakeactivity_type'

        # One related entity ---
        FakeActivity.objects.create(user=user, title='Comiket', type=atype)

        response = self.assertGET200(url)
        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        self.assertEqual(
            ngettext(
                'ERROR: {count} instance of «{model}» uses «{instance}» '
                'so the deletion is not possible.',
                'ERROR: {count} instances of «{model}» use «{instance}» '
                'so the deletion is not possible.',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeActivity, count=1),
                instance=atype,
            ),
            replace_field.initial,
        )

        # Two related entities ---
        FakeActivity.objects.create(user=user, title='Comicon', type=atype)

        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'ERROR: {count} instance of «{model}» uses «{instance}» '
                'so the deletion is not possible.',
                'ERROR: {count} instances of «{model}» use «{instance}» '
                'so the deletion is not possible.',
                2
            ).format(
                count=2,
                model=smart_model_verbose_name(model=FakeActivity, count=2),
                instance=atype,
            ),
            self.get_form_or_fail(response).fields[fname].initial
        )

        response = self.assertPOST200(url)
        self.assertFormError(
            self.get_form_or_fail(response),
            field=fname, errors=_('Deletion is not possible.'),
        )

    def test_set_default(self):
        """on_delete=SET_DEFAULT."""
        user = self.login_as_root_and_get()
        default_status = FakeTicketStatus.objects.get(id=1)
        status2del = FakeTicketStatus.objects.create(name='Duplicated')
        url = self._build_url(status2del)
        fname = 'replace_creme_core__faketicket_status'

        # No related entity ---
        response = self.assertGET200(url)
        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        self.assertEqual(
            _('OK: no instance of «{model}» have to be updated.').format(
                model=smart_model_verbose_name(model=FakeTicket, count=0),
            ),
            replace_field.initial,
        )

        # One related entity ---
        create_ticket = partial(FakeTicket.objects.create, user=user)
        ticket1 = create_ticket(title='Bug #1', status=status2del)

        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be set to «{fallback}»).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be set to «{fallback}»).',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeTicket, count=1),
                instance=status2del,
                fallback=default_status,
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # Two related entity ---
        create_ticket(title='Bug #2', status=status2del)

        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be set to «{fallback}»).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be set to «{fallback}»).',
                2
            ).format(
                count=2,
                model=smart_model_verbose_name(model=FakeTicket, count=2),
                instance=status2del,
                fallback=default_status,
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeTicketStatus)
        self.assertReplacersEqual(
            [('fixed_value', FakeTicket, 'status', default_status)],
            dcom,
        )

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(status2del)
        self.assertEqual(default_status, self.refresh(ticket1).status)

        hline = HistoryLine.objects.filter(entity=ticket1.id).order_by('-id').first()
        self.assertIsNotNone(hline)
        self.assertEqual(TYPE_EDITION, hline.type)
        self.assertListEqual(
            [['status_id', status2del.id, default_status.id]],
            hline.modifications,
        )

    def test_set(self):
        """on_delete=SET."""
        user = self.login_as_root_and_get()
        prio2del = FakeTicketPriority.objects.create(name='Not so important')
        url = self._build_url(prio2del)
        fname = 'replace_creme_core__faketicket_priority'

        # No related entity ----
        response = self.assertGET200(url)
        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertIsInstance(replace_field, CharField)
        self.assertIsInstance(replace_field.widget, Label)
        self.assertEqual(
            _('OK: no instance of «{model}» have to be updated.').format(
                model=smart_model_verbose_name(model=FakeTicket, count=0),
            ),
            replace_field.initial,
        )

        # One related entity ----
        create_ticket = partial(FakeTicket.objects.create, user=user)
        ticket1 = create_ticket(title='Bug #1', priority=prio2del)

        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be set to the fallback value).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be set to the fallback value).',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeTicket, count=1),
                instance=prio2del,
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # One related entity ----
        ticket2 = create_ticket(title='Bug #2', priority=prio2del)

        response = self.assertGET200(url)
        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» uses «{instance}» & '
                'will be updated (the field will be set to the fallback value).',
                'BEWARE: {count} instances of «{model}» use «{instance}» & '
                'will be updated (the field will be set to the fallback value).',
                2
            ).format(
                count=2,
                model=smart_model_verbose_name(model=FakeTicket, count=2),
                instance=prio2del,
            ),
            self.get_form_or_fail(response).fields[fname].initial,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeTicketPriority)
        replacer = self.get_alone_element(dcom.replacers)
        self.assertEqual('SET', replacer.type_id)
        self.assertEqual(FakeTicket, replacer.model_field.model)
        self.assertEqual('priority', replacer.model_field.name)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(prio2del)

        fallback_priority = self.refresh(ticket1).priority
        self.assertIsNotNone(fallback_priority)
        self.assertEqual('Deleted', fallback_priority.name)

        self.assertEqual(fallback_priority, self.refresh(ticket2).priority)

        hline = HistoryLine.objects.filter(entity=ticket2.id).order_by('-id').first()
        self.assertIsNotNone(hline)
        self.assertEqual(TYPE_EDITION, hline.type)
        self.assertListEqual(
            [['priority_id', prio2del.id, fallback_priority.id]],
            hline.modifications,
        )

    def test_model_with_m2m(self):
        """Deleted model gets a M2M field (bugfix).
        + no 'disabled' field.
        """
        self.login_as_root()

        create_skill = FakeSkill.objects.create
        skill1 = create_skill(name='Python')
        skill2 = create_skill(name='Algorithm')

        training1 = FakeTraining.objects.create(name='Python for beginners')
        training1.skills.set([skill1, skill2])

        url = self._build_url(training1)

        # GET ---
        response1 = self.assertGET200(url)
        with self.assertNoException():
            fields = response1.context['form'].fields

        self.assertFalse(fields)

        # POST ---
        self.assertNoFormError(self.client.post(url))

        dcom = self.get_deletion_command_or_fail(FakeTraining)
        self.assertFalse(dcom.replacers)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(training1)
        self.assertStillExists(skill1)

    def test_already_disabled(self):
        """'Disabled' is not overridden."""
        self.login_as_root()

        disabled = now() - timedelta(days=3)
        pos2del = FakePosition.objects.create(title='Kunoichi', disabled=disabled)

        self.assertNoFormError(self.client.post(self._build_url(pos2del)))

        pos2del = self.assertStillExists(pos2del)
        self.assertDatetimesAlmostEqual(disabled, pos2del.disabled)

    def test_m2m__no_replace(self):
        user = self.login_as_root_and_get()
        folder = FakeFolder.objects.create(user=user, title='Pictures')

        create_cat = FakeDocumentCategory.objects.create
        cat1    = create_cat(name='Pictures')
        cat2    = create_cat(name='Music')
        cat3    = create_cat(name='Video')
        cat2del = create_cat(name='Pix')

        doc = FakeDocument.objects.create(
            user=user, title='Pix1', linked_folder=folder,
        )
        doc.categories.set([cat2del, cat3])

        url = self._build_url(cat2del)

        # GET ---
        response = self.assertGET200(url)

        with self.assertNoException():
            fields = response.context['form'].fields
            replace_field = fields['replace_creme_core__fakedocument_categories']
            choices = [*replace_field.choices]

        self.assertEqual(
            '{} - {}'.format('Test Document', _('Categories')),
            replace_field.label,
        )

        self.assertFalse(replace_field.required)

        # self.assertInChoices(value='',      label='---------', choices=choices)
        self.assertInChoices(value='', label=_('- Select an option -'), choices=choices)
        self.assertInChoices(value=cat1.id, label=str(cat1),   choices=choices)
        self.assertInChoices(value=cat2.id, label=str(cat2),   choices=choices)
        self.assertNotInChoices(value=cat2del.id, choices=choices)

        self.assertEqual(1, len(fields), fields)

        # POST ---
        response = self.client.post(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeDocumentCategory)
        self.assertEqual(str(cat2del.id), dcom.pk_to_delete)
        self.assertReplacersEqual([], dcom)
        self.assertEqual(1, dcom.total_count)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(cat2del)
        self.assertListEqual([cat3], [*doc.categories.all()])

    def test_m2m__replace(self):
        user = self.login_as_root_and_get()
        folder = FakeFolder.objects.create(user=user, title='Pictures')

        create_cat = FakeDocumentCategory.objects.create
        cat1    = create_cat(name='Pictures')
        cat2    = create_cat(name='Music')
        cat2del = create_cat(name='Pix')

        create_doc = partial(FakeDocument.objects.create, user=user, linked_folder=folder)
        doc1 = create_doc(title='Summer pix')
        doc1.categories.set([cat2del, cat2])

        doc2 = create_doc(title='X-mas pix')
        # After replacement, "cat1" should not be duplicated
        doc2.categories.set([cat2del, cat1])

        response = self.client.post(
            self._build_url(cat2del),
            data={'replace_creme_core__fakedocument_categories': cat1.id},
        )
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeDocumentCategory)
        self.assertReplacersEqual(
            [('fixed_value', FakeDocument, 'categories', cat1)],
            dcom,
        )
        self.assertEqual(2, dcom.total_count)

        job = dcom.job
        self.assertEqual(deletor_type.id, job.type_id)
        self.assertEqual(user, job.user)

        deletor_type.execute(job)
        self.assertDoesNotExist(cat2del)
        self.assertCountEqual([cat1, cat2], [*doc1.categories.all()])
        self.assertListEqual([cat1], [*doc2.categories.all()])

    def test_m2m__not_blank(self):
        self.login_as_root()

        create_ing = FakeIngredient.objects.create
        ing1    = create_ing(name='Courgette')
        ing2    = create_ing(name='Onion')
        ing2del = create_ing(name='Zucchini')

        response = self.assertGET200(self._build_url(ing2del))

        with self.assertNoException():
            fields = response.context['form'].fields
            replace_field = fields['replace_creme_core__fakerecipe_ingredients']
            choices = [*replace_field.choices]

        self.assertTrue(replace_field.required)
        self.assertInChoices(value=ing1.id, label=str(ing1), choices=choices)
        self.assertInChoices(value=ing2.id, label=str(ing2), choices=choices)
        self.assertNotInChoices(value=ing2del.id, choices=choices)
        self.assertNotInChoices(value='',         choices=choices)

    def test_hidden_related(self):
        """ForeignKey(..., related_name='+', ...) => use the field anyway."""
        self.login_as_root()
        self.assertIsNone(DeletionCommand.objects.first())

        lform     = FakeLegalForm.objects.create(title='Ninja clan[OK]')
        lform2del = FakeLegalForm.objects.create(title='Ninja army[OK]')

        response = self.assertGET200(self._build_url(lform2del))

        with self.assertNoException():
            replace_field = response.context['form'].fields[
                'replace_creme_core__fakeorganisation_legal_form'
            ]
            choices = [*replace_field.choices]

        self.assertEqual(
            '{} - {}'.format('Test Organisation', _('Legal form')),
            replace_field.label
        )

        # self.assertInChoices(value='',       label='---------', choices=choices)
        self.assertInChoices(value='', label=_('- Select an option -'), choices=choices)
        self.assertInChoices(value=lform.id, label=str(lform),  choices=choices)
        self.assertNotInChoices(value=lform2del.id, choices=choices)

    def test_hidden_fields__set_null(self):
        """on_delete=SET_NULL."""
        self.login_as_root()
        self.assertIs(
            FakeContact._meta.get_field('position').remote_field.on_delete,
            SET_NULL,
        )

        FieldsConfig.objects.create(
            content_type=FakeContact,
            descriptions=[('position', {FieldsConfig.HIDDEN: True})],
        )

        pos2del = FakePosition.objects.create(title='Kunoichi')
        url = self._build_url(pos2del)

        # GET ---
        response = self.assertGET200(url)
        self.assertNotIn(
            'replace_creme_core__fakecontact_position',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakePosition)
        self.assertEqual(str(pos2del.id), dcom.pk_to_delete)
        self.assertReplacersEqual(
            [('fixed_value', FakeContact, 'position', None)],
            dcom,
        )

        self.assertListEqual(
            [
                _('Deleting «{object}» ({model})').format(
                    object=pos2del.title, model='Test People position',
                ),
                # NB: hidden
                # _('Empty «{model} - {field}»').format(
                #        model='Test Contact',
                #        field=_('Position'),
                # ),
            ],
            deletor_type.get_description(dcom.job),
        )

    def test_hidden_fields__set(self):
        """on_delete=SET."""
        self.login_as_root()
        FieldsConfig.objects.create(
            content_type=FakeTicket,
            descriptions=[('priority', {FieldsConfig.HIDDEN: True})],
        )

        prio2del = FakeTicketPriority.objects.create(name='Not so important')
        url = self._build_url(prio2del)

        # GET ---
        response = self.assertGET200(url)
        self.assertNotIn(
            'replace_creme_core__faketicket_priority',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeTicketPriority)
        self.assertFalse(dcom.replacers)

    def test_hidden_fields__set_default(self):
        """on_delete=SET_DEFAULT."""
        self.login_as_root()
        FieldsConfig.objects.create(
            content_type=FakeTicket,
            descriptions=[('status', {FieldsConfig.HIDDEN: True})],
        )

        status2del = FakeTicketStatus.objects.create(name='Duplicated')
        url = self._build_url(status2del)

        # GET ---
        response = self.assertGET200(url)
        self.assertNotIn(
            'replace_creme_core__faketicket_status',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeTicketStatus)
        self.assertReplacersEqual(
            [('fixed_value', FakeTicket, 'status', FakeTicketStatus.objects.get(id=1))],
            dcom,
        )

    def test_hidden_fields__cascade(self):
        """on_delete=CASCADE."""
        user = self.login_as_root_and_get()
        FieldsConfig.objects.create(
            content_type=FakeProduct,
            descriptions=[('type', {FieldsConfig.HIDDEN: True})],
        )

        create_prod_type = FakeProductType.objects.create
        prodtype2del = create_prod_type(name='Duplicated weapon')

        url = self._build_url(prodtype2del)
        fname = 'replace_creme_core__fakeproduct_type'

        # No related entity ---
        response = self.assertGET200(url)
        self.assertNotIn(fname, self.get_form_or_fail(response).fields)

        # One related entity ---
        FakeProduct.objects.create(user=user, name='Shovel', type=prodtype2del)
        response = self.assertGET200(url)

        with self.assertNoException():
            replace_field = response.context['form'].fields[fname]

        self.assertEqual(
            ngettext(
                'BEWARE: {count} instance of «{model}» will be deleted.',
                'BEWARE: {count} instances of «{model}» will be deleted.',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeProduct, count=1),
            ),
            replace_field.initial,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeProductType)
        self.assertFalse(dcom.replacers)

    def test_hidden_fields__protect__no_related(self):
        """on_delete=PROTECT + no related entity."""
        self.login_as_root()
        FieldsConfig.objects.create(
            content_type=FakeActivity,
            descriptions=[('type', {FieldsConfig.HIDDEN: True})],
        )

        atype2del = FakeActivityType.objects.create(name='Show')
        url = self._build_url(atype2del)

        # GET ---
        response = self.assertGET200(url)
        self.assertNotIn(
            'replace_creme_core__fakeactivity_type',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeActivityType)
        self.assertFalse(dcom.replacers)

    def test_hidden_fields__protect__related(self):
        """on_delete=PROTECT + related entity."""
        user = self.login_as_root_and_get()
        FieldsConfig.objects.create(
            content_type=FakeActivity,
            descriptions=[('type', {FieldsConfig.HIDDEN: True})],
        )

        atype2del = FakeActivityType.objects.create(name='Show')
        url = self._build_url(atype2del)
        fname = 'replace_creme_core__fakeactivity_type'

        FakeActivity.objects.create(user=user, title='Comiket', type=atype2del)

        # GET ---
        response1 = self.assertGET200(url)

        with self.assertNoException():
            replace_field = response1.context['form'].fields[fname]

        self.assertEqual(
            ngettext(
                'ERROR: {count} instance of «{model}» uses «{instance}» so '
                'the deletion is not possible.',
                'ERROR: {count} instances of «{model}» use «{instance}» so '
                'the deletion is not possible.',
                1
            ).format(
                count=1,
                model=smart_model_verbose_name(model=FakeActivity, count=1),
                instance=atype2del,
            ),
            replace_field.initial,
        )

        # POST ---
        response2 = self.assertPOST200(url)
        self.assertFormError(
            self.get_form_or_fail(response2),
            field=fname, errors=_('Deletion is not possible.'),
        )

    def test_hidden_fields__replace_null(self):
        """on_delete=CREME_REPLACE_NULL."""
        user = self.login_as_root_and_get()
        FieldsConfig.objects.create(
            content_type=FakeContact,
            descriptions=[('civility', {FieldsConfig.HIDDEN: True})],
        )

        civ2del = FakeCivility.objects.create(title='Kun')
        FakeContact.objects.create(
            user=user, civility=civ2del,
            last_name='Hattori', first_name='Hanzo',
        )

        url = self._build_url(civ2del)

        # GET ---
        response = self.assertGET200(url)
        self.assertNotIn(
            'replace_creme_core__fakecontact_civility',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.assertPOST200(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeCivility)
        self.assertReplacersEqual(
            [('fixed_value', FakeContact, 'civility', None)],
            dcom,
        )

    def test_hidden_fields__replace__no_related(self):
        """on_delete=CREME_REPLACE + no related entity."""
        self.login_as_root()
        FieldsConfig.objects.create(
            content_type=FakeOrganisation,
            descriptions=[('sector', {FieldsConfig.HIDDEN: True})],
        )

        create_sector = FakeSector.objects.create
        sector1    = create_sector(title='Bo')
        sector2del = create_sector(title='Gun')

        url = self._build_url(sector2del)

        fname1 = 'replace_creme_core__fakecontact_sector'
        fname2 = 'replace_creme_core__fakeorganisation_sector'

        # GET ---
        response = self.assertGET200(url)

        fields = response.context['form'].fields
        self.assertIn(fname1, fields)
        self.assertNotIn(fname2, fields)

        # POST ---
        response = self.assertPOST200(url, data={fname1: sector1.id})
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeSector)
        self.assertReplacersEqual(
            [('fixed_value', FakeContact, 'sector', sector1)],
            dcom,
        )

    def test_hidden_fields__replace__related(self):
        """on_delete=CREME_REPLACE + some related entity."""
        user = self.login_as_root_and_get()
        FieldsConfig.objects.create(
            content_type=FakeOrganisation,
            descriptions=[('sector', {FieldsConfig.HIDDEN: True})],
        )

        create_sector = FakeSector.objects.create
        sector1    = create_sector(title='Bo')
        sector2del = create_sector(title='Gun')

        FakeOrganisation.objects.create(user=user, name='Turtles', sector=sector2del)

        url = self._build_url(sector2del)

        fname1 = 'replace_creme_core__fakecontact_sector'
        fname2 = 'replace_creme_core__fakeorganisation_sector'

        # GET ---
        response = self.assertGET200(url)

        fields = response.context['form'].fields
        self.assertIn(fname1, fields)

        with self.assertNoException():
            replace_field = fields[fname2]
            choices = [*replace_field.choices]

        self.assertTrue(replace_field.required)

        self.assertNotInChoices(value='', choices=choices)
        self.assertInChoices(value=sector1.id, label=str(sector1), choices=choices)
        self.assertNotInChoices(value=sector2del.id, choices=choices)

        # POST ---
        response = self.client.post(
            url,
            data={
                fname1: sector1.id,
                fname2: sector1.id,
            },
        )
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeSector)
        self.assertReplacersEqual(
            [
                ('fixed_value', FakeContact,      'sector', sector1),
                ('fixed_value', FakeOrganisation, 'sector', sector1),
            ],
            dcom,
        )

    def test_hidden_m2m(self):
        user = self.login_as_root_and_get()
        FieldsConfig.objects.create(
            content_type=FakeDocument,
            descriptions=[('categories', {FieldsConfig.HIDDEN: True})],
        )

        folder = FakeFolder.objects.create(user=user, title='Pictures')
        cat2del = FakeDocumentCategory.objects.create(name='Pix')

        doc = FakeDocument.objects.create(
            user=user, title='Pix1', linked_folder=folder,
        )
        doc.categories.set([cat2del])

        url = self._build_url(cat2del)

        # GET ---
        response = self.assertGET200(url)

        self.assertNotIn(
            'replace_creme_core__fakedocument_categories',
            self.get_form_or_fail(response).fields,
        )

        # POST ---
        response = self.client.post(url)
        self.assertNoFormError(response)

        dcom = self.get_deletion_command_or_fail(FakeDocumentCategory)
        self.assertReplacersEqual([], dcom)

        deletor_type.execute(dcom.job)
        self.assertDoesNotExist(cat2del)
        self.assertFalse(doc.categories.all())

    def test_efilter_conditions__replace(self):
        self.login_as_root()

        create_sector = FakeSector.objects.create
        sector1 = create_sector(title='Bo')
        # sector2 = create_sector(title='Blade')
        create_sector(title='Blade')
        sector3 = create_sector(title='Nunchaku')
        sector_to_del = create_sector(title='Gun')

        efilter_to_update1 = EntityFilter.objects.smart_update_or_create(
            pk='test-filter_using_replaced', name='Armed',
            model=FakeOrganisation, is_custom=True,
            conditions=[
                condition_handler.RegularFieldConditionHandler.build_condition(
                    model=FakeOrganisation,
                    operator=operators.EqualsOperator,
                    field_name='sector',
                    values=[str(sector_to_del.uuid), str(sector1.uuid)],
                ),
            ],
        )
        # efilter_to_update2 = EntityFilter.objects.smart_update_or_create(
        EntityFilter.objects.smart_update_or_create(
            pk='test-filter_using_replaced_deep', name='Related is not armed',
            model=FakeResource, is_custom=True,
            conditions=[
                condition_handler.RegularFieldConditionHandler.build_condition(
                    model=FakeResource,
                    operator=operators.EqualsNotOperator,
                    field_name='linked_contact__sector',
                    values=[str(sector_to_del.uuid), str(sector3.uuid)],
                ),
            ],
        )
        # efilter_to_ignore = EntityFilter.objects.smart_update_or_create(
        EntityFilter.objects.smart_update_or_create(
            pk='test-ignored', name='Armed',
            model=FakeOrganisation, is_custom=True,
            conditions=[
                condition_handler.RegularFieldConditionHandler.build_condition(
                    model=FakeOrganisation,
                    operator=operators.EqualsOperator,
                    field_name='sector', values=[str(sector1.uuid)],
                ),
            ],
        )

        self.assertDictEqual(
            {
                'operator': 'equals',
                'values': [str(sector_to_del.uuid), str(sector1.uuid)],
            },
            efilter_to_update1.get_conditions()[0].value,
        )

        url = reverse(
            'creme_config__delete_instance',
            args=('creme_core', 'fake_sector', sector_to_del.pk),
        )
        self.assertGET409(url)
        # TODO: rework with soft ref replacement
        # response = self.assertGET200(url)
        #
        # fname_contact = 'replace_creme_core__fakecontact_sector'
        # fname_orga    = 'replace_creme_core__fakeorganisation_sector'
        #
        # with self.assertNoException():
        #     fields = response.context['form'].fields
        #     replace_contact_f = fields[fname_contact]
        #     contact_choices = [*replace_contact_f.choices]
        #
        # self.assertInChoices(value=sector1.id, label=str(sector1), choices=contact_choices)
        # self.assertInChoices(value=sector2.id, label=str(sector2), choices=contact_choices)
        # self.assertNotInChoices(value=sector_to_del.id, choices=contact_choices)
        #
        # self.assertIn(fname_orga, fields)
        #
        # # POST ---
        # self.assertNoFormError(self.client.post(
        #     url,
        #     data={
        #         fname_contact: sector1.id,
        #         fname_orga: sector2.id,
        #     },
        # ))
        # self.assertStillExists(sector_to_del)
        #
        # # RUN ---
        # job = self.get_object_or_fail(Job, type_id=deletor_type.id)
        #
        # dcom = self.get_object_or_fail(DeletionCommand, job=job)
        # self.assertEqual(2, dcom.total_count)
        # self.assertEqual(0, dcom.updated_count)
        #
        # deletor_type.execute(job)
        # self.assertDoesNotExist(sector_to_del)
        # self.assertEqual(2, self.refresh(dcom).updated_count)
        #
        # # efilter1 --
        # condition_value1 = self.get_alone_element(
        #     self.refresh(efilter_to_update1).get_conditions()
        # ).value
        # self.assertIsDict(condition_value1, length=2)
        # self.assertEqual('equals', condition_value1.get('operator'))
        # self.assertCountEqual(  # NB: order of keys may have changed
        #     [str(sector1.uuid), str(sector2.uuid)], condition_value1.get('values'),
        # )
        #
        # # efilter2 --
        # condition_value2 = self.get_alone_element(
        #     self.refresh(efilter_to_update2).get_conditions()
        # ).value
        # self.assertIsDict(condition_value2, length=2)
        # self.assertEqual('equals', condition_value1.get('operator'))
        # self.assertCountEqual(  # NB: order of keys may have changed
        #     [str(sector1.uuid), str(sector3.uuid)], condition_value2.get('values'),
        # )
        #
        # # efilter_to_ignore --
        # self.assertListEqual(
        #     [{'operator': 'equals', 'values': [str(sector1.uuid)]}],
        #     [c.value for c in self.refresh(efilter_to_ignore).get_conditions()],
        # )

    def test_efilter_conditions__set_null(self):
        """NULL => value is removed from conditions."""
        self.login_as_root()
        self.assertIs(
            FakeContact._meta.get_field('position').remote_field.on_delete,
            SET_NULL,
        )

        pos = FakePosition.objects.create(title='Kunoichi')
        pos_to_del = FakePosition.objects.create(title='Kuno-ichi')

        # efilter_to_update = EntityFilter.objects.smart_update_or_create(
        EntityFilter.objects.smart_update_or_create(
            pk='test-filter_using_replaced', name='Kunoichis',
            model=FakeContact, is_custom=True,
            conditions=[
                condition_handler.RegularFieldConditionHandler.build_condition(
                    model=FakeContact,
                    operator=operators.EQUALS,
                    field_name='position',
                    values=[str(pos_to_del.uuid), str(pos.uuid)],
                ),
            ],
        )

        # POST ---
        self.assertPOST409(reverse(
            'creme_config__delete_instance',
            args=('creme_core', 'fake_position', pos_to_del.pk),
        ))

        # TODO: rework with future replacement logic
        # self.assertNoFormError(self.client.post(reverse(
        #     'creme_config__delete_instance',
        #     args=('creme_core', 'fake_position', pos_to_del.pk),
        # )))
        # pos_to_del = self.assertStillExists(pos_to_del)
        #
        # # RUN ---
        # job = self.get_object_or_fail(Job, type_id=deletor_type.id)
        #
        # dcom = self.get_deletion_command_or_fail(FakePosition)
        # self.assertEqual(1, dcom.total_count)
        # self.assertEqual(0, dcom.updated_count)
        #
        # deletor_type.execute(job)
        # self.assertDoesNotExist(pos_to_del)
        # self.assertEqual(1, self.refresh(dcom).updated_count)
        # self.assertDictEqual(
        #     {'operator': 'equals', 'values': [str(pos.uuid)]},
        #     self.get_alone_element(
        #         self.refresh(efilter_to_update).get_conditions()
        #     ).value,
        # )

    def test_uniqueness(self):
        user = self.login_as_root_and_get()
        self.assertFalse(DeletionCommand.objects.first())

        job = Job.objects.create(type_id=deletor_type.id, user=user)
        self.assertEqual(Job.STATUS_WAIT, job.status)

        pos2del1 = FakePosition.objects.create(title='Kunoichi')
        dcom = DeletionCommand.objects.create(
            content_type=FakePosition,
            job=job,
            pk_to_delete=str(pos2del1.pk),
            deleted_repr=str(pos2del1),
        )

        pos2del2 = FakePosition.objects.create(title='Ronin')
        url = self._build_url(pos2del2)

        msg = _(
            'A deletion process for an instance of «{model}» already exists.'
        ).format(model='Test People position')
        self.assertContains(self.client.get(url), msg, status_code=409)

        # ---
        job.status = Job.STATUS_ERROR
        job.save()
        self.assertContains(self.client.get(url), msg, status_code=409)

        # ---
        job.status = Job.STATUS_OK
        job.save()
        response = self.assertGET200(url)
        self.assertIn('form', response.context)
        self.assertDoesNotExist(job)
        self.assertDoesNotExist(dcom)

    def test_blocking_soft_ref__credential_filter__no_filter(self):
        self.login_as_root()
        sector_to_del = FakeSector.objects.create(title='Visual arts')
        other_sector = FakeSector.objects.create(title='Music')

        position = FakePosition.objects.create(title='Colliding', uuid=sector_to_del.uuid)

        EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion_not_creds',
            name='I am a regular filter',
            entity_type=FakeContact,
            # filter_type=EF_REGULAR,  # <===
        ).set_conditions(
            [condition_handler.RegularFieldConditionHandler.build_condition(
                model=FakeContact,
                operator=operators.EqualsOperator,
                field_name='sector',
                values=[str(sector_to_del.uuid)],
            )],
            check_cycles=False, check_privacy=False,
        )
        EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion_other',
            name='Musicians',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [condition_handler.RegularFieldConditionHandler.build_condition(
                model=FakeContact,
                operator=operators.EqualsOperator,
                field_name='sector',
                values=[str(other_sector.uuid)],  # <===
                filter_type=EF_CREDENTIALS,
            )],
            check_cycles=False, check_privacy=False,
        )
        EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion_other_model',
            name='Position sector',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [condition_handler.RegularFieldConditionHandler.build_condition(
                model=FakeContact,
                operator=operators.EqualsOperator,
                field_name='position',
                values=[str(position.uuid)],  # <=== same as sector_to_del
                filter_type=EF_CREDENTIALS,
            )],
            check_cycles=False, check_privacy=False,
        )
        # TODO: rework with future replacement of soft-refs
        self.assertGET409(self._build_url(sector_to_del))
        # self.assertGET200(self._build_url(sector_to_del))

    def test_blocking_soft_ref__credential_filter__one_filter(self):
        self.login_as_root()
        sector = FakeSector.objects.create(title='Music')
        efilter = EntityFilter.objects.create(
            id='creme_config-tests_blocked_deletion',
            name='Musicians',
            entity_type=FakeContact,
            filter_type=EF_CREDENTIALS,
        ).set_conditions(
            [
                condition_handler.RegularFieldConditionHandler.build_condition(
                    model=FakeContact,
                    operator=operators.EqualsOperator,
                    field_name='sector', values=[str(sector.uuid)],
                    filter_type=EF_CREDENTIALS,
                ),
            ],
            check_cycles=False, check_privacy=False,
        )
        # self.assertContains(
        #     self.client.get(self._build_url(sector)),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'credentials filters: {filters}'
        #     ).format(item=sector, filters=efilter.name),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            self._build_url(sector), HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model='Test sector'),
            dependencies=[efilter],
        )

    def test_blocking_soft_ref__credential_filter__two_filters(self):
        self.login_as_root()
        sector = FakeSector.objects.create(title='Comics')

        def create_filter(name):
            return EntityFilter.objects.create(
                id=f'creme_config-tests_blocked_deletion-{slugify(name)}',
                name=name,
                entity_type=FakeContact,
                filter_type=EF_CREDENTIALS,
            ).set_conditions(
                [
                    condition_handler.RegularFieldConditionHandler.build_condition(
                        model=FakeContact,
                        operator=operators.EqualsOperator,
                        field_name='sector', values=[str(sector.uuid)],
                        filter_type=EF_CREDENTIALS,
                    ),
                ],
                check_cycles=False, check_privacy=False,
            )

        efilter1 = create_filter(name='Comics editor')
        efilter2 = create_filter(name='Comics drawer')

        # self.assertContains(
        #     self.client.get(self._build_url(sector)),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'credentials filters: {filters}'
        #     ).format(item=sector, filters=f'{efilter2.name}, {efilter1.name}'),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            self._build_url(sector), HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model='Test sector'),
            dependencies=[efilter1, efilter2],
        )

    def test_blocking_soft_ref__workflow__none(self):
        self.login_as_root()
        create_sector = FakeSector.objects.create
        sector_to_del = create_sector(title='Music')
        other_sector = create_sector(title='Music')

        position = FakePosition.objects.create(title='Colliding', uuid=sector_to_del.uuid)

        Workflow.objects.create(
            title='Not blocking (different instance)',
            content_type=FakeOrganisation,
            trigger=workflows.EntityCreationTrigger(model=FakeOrganisation),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=FakeContact),
                conditions=[
                    condition_handler.RegularFieldConditionHandler.build_condition(
                        model=FakeContact,
                        operator=operators.EQUALS,
                        field_name='sector',
                        values=[str(other_sector.uuid)],  # <===
                    ),
                    condition_handler.RegularFieldConditionHandler.build_condition(
                        model=FakeContact,
                        operator=operators.EQUALS,
                        field_name='position',  # <===
                        values=[str(position.uuid)],
                    ),
                ],
            ),
        )
        self.assertGET200(self._build_url(sector_to_del))

    def test_blocking_soft_ref__workflow__one_workflow(self):
        self.login_as_root()
        sector = FakeSector.objects.create(title='Music')
        wf = Workflow.objects.create(
            title='My blocking WF',
            content_type=FakeContact,
            trigger=workflows.EntityCreationTrigger(model=FakeContact),
            conditions=WorkflowConditions().add(
                source=workflows.CreatedEntitySource(model=FakeContact),
                conditions=[
                    condition_handler.RegularFieldConditionHandler.build_condition(
                        model=FakeContact,
                        operator=operators.EQUALS,
                        field_name='sector', values=[str(sector.uuid)],
                    ),
                ],
            ),
        )
        # self.assertContains(
        #     self.client.get(self._build_url(sector)),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'Workflows (in conditions): {workflows}'
        #     ).format(item=sector, workflows=wf.title),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            self._build_url(sector), HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model='Test sector'),
            dependencies=[wf],
        )

    def test_blocking_soft_ref__workflow__two_workflows(self):
        self.login_as_root()
        sector = FakeSector.objects.create(title='Music')

        def create_workflow(title):
            return Workflow.objects.create(
                title=title,
                content_type=FakeContact,
                trigger=workflows.EntityCreationTrigger(model=FakeContact),
                conditions=WorkflowConditions().add(
                    source=workflows.CreatedEntitySource(model=FakeContact),
                    conditions=[
                        condition_handler.RegularFieldConditionHandler.build_condition(
                            model=FakeContact,
                            operator=operators.EQUALS,
                            field_name='sector', values=[str(sector.uuid)],
                        ),
                    ],
                ),
            )

        wf1 = create_workflow('Singers')
        wf2 = create_workflow('Musicians')
        # self.assertContains(
        #     self.client.get(self._build_url(sector)),
        #     text=_(
        #         'You cannot delete «{item}» because it is used by some '
        #         'Workflows (in conditions): {workflows}'
        #     ).format(item=sector, workflows=f'{wf2.title}, {wf1.title}'),
        #     status_code=409,
        #     html=True,
        # )
        response = self.assertGET409(
            self._build_url(sector), HTTP_X_REQUESTED_WITH='XMLHttpRequest',
        )
        self.assertBlockingDependenciesMessage(
            html=response.text,
            label=_(
                'This «{model}» can not be deleted because of its links with other elements:'
            ).format(model='Test sector'),
            dependencies=[wf1, wf2],
        )

    def test_customisation__disabled(self):
        """Deletion disabled
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()
        folder_cat = FakeFolderCategory.objects.create(name='PDFs')
        self.assertGET409(self._build_url(folder_cat))

    def test_customisation__custom_url(self):
        """Not vanilla-URL
        (see creme.creme_core.apps.CremeCoreConfig.register_creme_config()).
        """
        self.login_as_root()
        img_cat = FakeImageCategory.objects.first()
        self.assertGET409(self._build_url(img_cat))


class DeletorEndTestCase(CremeTestCase):
    @staticmethod
    def _build_finish_deletor_url(job):
        return reverse('creme_config__finish_deletor', args=(job.id,))

    def test_simple(self):
        user = self.login_as_root_and_get()

        job = Job.objects.create(
            type_id=deletor_type.id,
            user=user,
            status=Job.STATUS_OK,
        )

        pos2del1 = FakePosition.objects.create(title='Kunoichi')
        dcom = DeletionCommand.objects.create(
            content_type=FakePosition,
            job=job,
            pk_to_delete=str(pos2del1.pk),
            deleted_repr=str(pos2del1),
        )

        url = self._build_finish_deletor_url(job)
        self.assertGET405(url)
        self.assertPOST200(url)

        self.assertDoesNotExist(job)
        self.assertDoesNotExist(dcom)

    def test_other_user(self):
        """Other user's job."""
        self.login_as_root()

        job = Job.objects.create(
            type_id=deletor_type.id,
            user=self.create_user(0),
            status=Job.STATUS_OK,
        )
        self.assertPOST403(self._build_finish_deletor_url(job))

    def test_not_finished(self):
        """Job not finished."""
        user = self.login_as_root_and_get()

        job = Job.objects.create(
            type_id=deletor_type.id,
            user=user,
            status=Job.STATUS_WAIT,
        )
        self.assertPOST409(self._build_finish_deletor_url(job))

    def test_with_errors__no_message(self):
        """Job with errors (no message)."""
        user = self.login_as_root_and_get()

        job = Job.objects.create(
            type_id=deletor_type.id,
            user=user,
            status=Job.STATUS_OK,
        )
        JobResult.objects.create(job=job)
        self.assertContains(
            self.client.post(self._build_finish_deletor_url(job)),
            _('Error. Please contact your administrator.'),
            status_code=409,
        )

    def test_with_errors__message(self):
        """Job with errors (message)."""
        user = self.login_as_root_and_get()

        job = Job.objects.create(
            type_id=deletor_type.id,
            user=user,
            status=Job.STATUS_OK,
        )
        messages = ['Dependencies error.', '3 Contacts']
        JobResult.objects.create(job=job, messages=messages)

        response = self.client.post(self._build_finish_deletor_url(job))
        self.assertContains(response, messages[0], status_code=409)
        self.assertContains(response, messages[1], status_code=409)

    def test_bad_job_type(self):
        """Not deletor job."""
        user = self.login_as_root_and_get()
        job = Job.objects.create(
            type_id=reminder_type.id,
            user=user,
            status=Job.STATUS_OK,
        )
        self.assertPOST404(self._build_finish_deletor_url(job))


class GenericReorderingTestCase(CremeTestCase):
    @parameterized.expand([
        (2, 2, [
            (1, 'Music'), (2, 'Movie'), (3, 'Book'), (4, 'Web'),
        ]),
        (1, 4, [
            (1, 'Movie'), (2, 'Book'), (3, 'Web'), (4, 'Music'),
        ]),
        (4, 1, [
            (1, 'Web'), (2, 'Music'), (3, 'Movie'), (4, 'Book'),
        ]),
        (2, 3, [
            (1, 'Music'), (2, 'Book'), (3, 'Movie'), (4, 'Web'),
        ]),
    ])
    def test_reorder(self, target_order, next_order, expected):
        self.login_as_standard(admin_4_apps=['creme_core'])
        FakeSector.objects.all().delete()

        create_sector = FakeSector.objects.create
        create_sector(title='Music', order=1)
        create_sector(title='Movie', order=2)
        create_sector(title='Book',  order=3)
        create_sector(title='Web',   order=4)

        target = FakeSector.objects.get(order=target_order)

        url = reverse(
            'creme_config__reorder_instance',
            args=('creme_core', 'fake_sector', target.id),
        )
        data = {'target': next_order}

        self.assertGET405(url, data=data)

        self.assertPOST200(url, data=data)
        self.assertListEqual(
            expected,
            [*FakeSector.objects.order_by('order').values_list('order', 'title')],
        )

    def test_forbidden(self):
        self.login_as_standard()  # admin_4_apps=['creme_core']
        FakeSector.objects.all().delete()

        create_sector = FakeSector.objects.create
        s1 = create_sector(title='Music', order=1)
        create_sector(title='Movie', order=2)

        self.assertPOST403(
            reverse(
                'creme_config__reorder_instance',
                args=('creme_core', 'fake_sector', s1.id),
            ),
            data={'target': 2},
        )

    def test_not_logged(self):
        # self.login_as_...
        FakeSector.objects.all().delete()

        create_sector = FakeSector.objects.create
        s1 = create_sector(title='Music', order=1)
        create_sector(title='Movie', order=2)

        url = reverse(
            'creme_config__reorder_instance',
            args=('creme_core', 'fake_sector', s1.id),
        )
        response = self.assertPOST(302, url, data={'target': 1})
        self.assertRedirects(
            response,
            expected_url='{}?next={}'.format(reverse('creme_login'), url),
        )
