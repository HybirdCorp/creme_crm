################################################################################
#    Creme is a free/open-source Customer Relationship Management software
#    Copyright (C) 2009-2026  Hybird
#
#    This program is free software: you can redistribute it and/or modify
#    it under the terms of the GNU Affero General Public License as published by
#    the Free Software Foundation, either version 3 of the License, or
#    (at your option) any later version.
#
#    This program is distributed in the hope that it will be useful,
#    but WITHOUT ANY WARRANTY; without even the implied warranty of
#    MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
#    GNU Affero General Public License for more details.
#
#    You should have received a copy of the GNU Affero General Public License
#    along with this program.  If not, see <http://www.gnu.org/licenses/>.
################################################################################

from django.contrib.contenttypes.models import ContentType
from django.db.models import ProtectedError  # F
from django.shortcuts import get_object_or_404, render
from django.utils.html import format_html
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _
from django.utils.translation import ngettext

from creme.creme_core import utils
# from creme.creme_core.core.entity_filter import EF_CREDENTIALS, condition_handler
from creme.creme_core.core.exceptions import ConflictError
# from creme.creme_core.models import EntityFilter, EntityFilterCondition, Workflow
from creme.creme_core.models import (
    CustomField,
    CustomFieldEnumValue,
    DeletionCommand,
    Job,
)
# from creme.creme_core.utils.html import render_limited_list
# from creme.creme_core.utils.translation import verbose_instances_groups
from creme.creme_core.views import generic
from creme.creme_core.views.bricks import (
    BricksReloading,
    BrickStateExtraDataSetting,
)
from creme.creme_core.views.generic.base import EntityCTypeRelatedMixin
from creme.creme_core.views.generic.order import ReorderInstances
from creme.creme_core.views.utils import json_update_from_widget_response

from .. import bricks
from ..constants import BRICK_STATE_HIDE_DELETED_CFIELDS
from ..forms import custom_field as cf_forms
from . import base


class CustomFieldFirstCreationWizard(base.ConfigModelCreationWizard):
    form_list = [
        cf_forms.CustomFieldMainStep,
        cf_forms.CustomFieldConstraintsStep,
    ]
    model = CustomField
    title = _('New custom field configuration')

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.custom_field = CustomField()

    def get_form_instance(self, step):
        # We fill the instance with the previous step (so recursively all
        # previous should be used)
        self.validate_previous_steps(step)

        return self.custom_field


class CustomFieldCreationWizard(EntityCTypeRelatedMixin,
                                base.ConfigModelCreationWizard):
    form_list = [
        cf_forms.CustomFieldMainStep,
        cf_forms.CustomFieldConstraintsStep,
    ]
    model = CustomField

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.custom_field = CustomField()

    def get_form_instance(self, step):
        instance = self.custom_field
        instance.content_type = self.get_ctype()  # TODO: only step 0?

        # We fill the instance with the previous step (so recursively all
        # previous should be used)
        self.validate_previous_steps(step)

        return instance

    def get_title(self):
        return gettext('New custom field for «{model}»').format(
            model=self.get_ctype(),
        )


class Portal(base.ConfigPortal):
    template_name = 'creme_config/custom_field/portal.html'
    brick_classes = [bricks.CustomFieldsBrick]


class CustomFieldEdition(base.ConfigModelEdition):
    model = CustomField
    form_class = cf_forms.CustomFieldEditionForm
    pk_url_kwarg = 'field_id'

    def check_instance_permissions(self, instance, user):
        if instance.is_deleted:
            raise ConflictError(gettext('This custom field is deleted.'))


# class CustomFieldDeletion(base.ConfigDeletion):
class CustomFieldDeletion(generic.CremeDeletionMixin, base.ConfigDeletion):
    id_arg = 'id'
    # dependencies_limit = 3

    def check_instance_permissions(self, instance, user):
        times_used = instance.value_class.objects.filter(custom_field=instance).count()

        if times_used:
            raise ConflictError(
                ngettext(
                    'This custom field is still used by {count} entity, '
                    'so it cannot be deleted.',
                    'This custom field is still used by {count} entities, '
                    'so it cannot be deleted.',
                    times_used
                ).format(count=times_used)
            )

        # cond_type_ids = (
        #     condition_handler.CustomFieldConditionHandler.type_id,
        #     condition_handler.DateCustomFieldConditionHandler.type_id,
        # )
        # efilters = EntityFilter.objects.filter(
        #     conditions__type__in=cond_type_ids,
        #     conditions__name=instance.uuid,
        # )
        # if efilters:
        #     def efilter_to_link(efilter):
        #         url = efilter.get_absolute_url()
        #
        #         return format_html(
        #             '<a href="{url}" target="_blank">{label}</a>',
        #             url=url, label=efilter,
        #         ) if url else f'{efilter.name} *{efilter.registry.verbose_name}*'
        #
        #     raise ConflictError(
        #         _(
        #             'The custom field cannot be deleted because it is used '
        #             'in filter conditions: {filters}'
        #         ).format(
        #             filters=render_limited_list(
        #                 items=efilters,
        #                 limit=self.dependencies_limit,
        #                 render_item=efilter_to_link,
        #             ),
        #         )
        #     )
        #
        # cfield_uuid = str(instance.uuid)
        # workflows = [
        #     workflow
        #     for workflow in Workflow.objects.all_workflows()
        #     for source_conditions in workflow.conditions._conditions_per_source
        #     for condition in source_conditions['conditions']
        #     if condition.type in cond_type_ids and condition.name == cfield_uuid
        # ]
        # if workflows:
        #     raise ConflictError(
        #         gettext(
        #             'The custom field cannot be deleted because it is used by '
        #             'conditions of Workflow: {workflows}'
        #         ).format(
        #             workflows=', '.join(f'«{wf}»' for wf in workflows),
        #         )
        #     )

    def perform_deletion(self, request):
        cfield = get_object_or_404(
            CustomField,
            id=utils.get_from_POST_or_404(request.POST, self.id_arg),
        )
        if cfield.is_deleted:
            user = request.user
            self.check_instance_permissions(instance=cfield, user=user)

            try:
                cfield.delete()
            except ProtectedError as e:
                # TODO: factorise better?
                # raise ConflictError(
                #     _(
                #         'The custom field cannot be deleted because of its '
                #         'dependencies: {dependencies}'
                #     ).format(dependencies=render_limited_list(
                #         items=[*verbose_instances_groups(e.args[1])],
                #         limit=self.dependencies_limit,
                #     ))
                # ) from e
                raise ConflictError(format_html(
                    '<span>{message}</span>{dependencies}',
                    message=gettext(
                        'This custom field can not be deleted because of its '
                        'links with other elements:'
                    ),
                    dependencies=self.dependencies_to_html(
                        instance=self, dependencies=e.args[1], user=user,
                    ),
                )) from e
        else:
            cfield.is_deleted = True
            cfield.save()


class CustomFieldRestoration(base.ConfigDeletion):
    id_arg = 'id'

    def perform_deletion(self, request):
        CustomField.objects.filter(
            id=utils.get_from_POST_or_404(request.POST, self.id_arg),
        ).update(is_deleted=False)


class EnumMixin:
    def check_custom_field(self, cfield):
        if cfield.field_type not in (CustomField.ENUM, CustomField.MULTI_ENUM):
            raise ConflictError('Only ENUM/MULTI_ENUM are allowed.')


class CustomEnumsDetail(EnumMixin, generic.CremeModelDetail):
    model = CustomField
    template_name = 'creme_config/custom_field/enums.html'
    pk_url_kwarg = 'field_id'
    context_object_name = 'custom_field'
    bricks_reload_url_name = 'creme_config__reload_custom_enum_brick'
    brick_classes = [bricks.CustomEnumsBrick]

    def check_instance_permissions(self, instance, user):
        self.check_custom_field(instance)


class BaseCustomEnumAdding(EnumMixin, base.ConfigModelEdition):
    model = CustomField
    pk_url_kwarg = 'field_id'

    def check_instance_permissions(self, instance, user):
        self.check_custom_field(instance)

        if instance.is_deleted:
            raise ConflictError(gettext('This custom field is deleted.'))


class FromWidgetCustomEnumAdding(BaseCustomEnumAdding):
    form_class = cf_forms.CustomEnumAddingForm
    submit_label = _('Add this new choice')

    def form_valid(self, form):
        super().form_valid(form=form)

        return json_update_from_widget_response(self.object)


class CustomEnumsAdding(BaseCustomEnumAdding):
    form_class = cf_forms.CustomEnumsAddingForm
    submit_label = _('Add these new choices')


class CustomEnumEdition(base.ConfigModelEdition):
    model = CustomFieldEnumValue
    pk_url_kwarg = 'enum_id'
    form_class = cf_forms.CustomEnumEditionForm

    def check_instance_permissions(self, instance, user):
        if instance.custom_field.is_deleted:
            raise ConflictError(gettext('This custom field is deleted.'))


class CustomEnumReordering(base.ConfigPermissionsMixin, ReorderInstances):
    pk_url_kwarg = 'enum_id'

    def get_queryset(self):
        # TODO: rework ReorderInstances => attributes (remove mixin??)
        self.check_view_permissions(user=self.request.user)

        evalue = get_object_or_404(
            CustomFieldEnumValue, pk=self.kwargs[self.pk_url_kwarg],
        )

        return CustomFieldEnumValue.objects.filter(custom_field=evalue.custom_field_id)


class CustomEnumDeletion(generic.CremeDeletionMixin, base.ConfigModelEdition):
    model = CustomFieldEnumValue
    pk_url_kwarg = 'enum_id'
    form_class = cf_forms.CustomEnumDeletionForm
    template_name = 'creme_core/generics/blockform/delete-popup.html'
    job_template_name = 'creme_config/deletion-job-popup.html'
    title = _('Replace & delete «{object}»')
    submit_label = _('Delete the choice')

    # def _check_soft_references__efilters(self, instance, user):
    #     efilter_names = set()
    #
    #     for cond in EntityFilterCondition.objects.filter(
    #         filter__filter_type=EF_CREDENTIALS,
    #         type=condition_handler.CustomFieldConditionHandler.type_id,
    #         name=str(instance.custom_field.uuid),
    #         value__values__regex=f'"{instance.uuid}"',
    #     ).annotate(filter_name=F('filter__name')):
    #         efilter_names.add(cond.filter_name)
    #
    #     if efilter_names:
    #         raise ConflictError(
    #             gettext(
    #                 'You cannot delete «{item}» because it is used by some '
    #                 'credentials filters: {filters}'
    #             ).format(
    #                 item=instance,
    #                 filters=', '.join(sorted(efilter_names)),
    #             )
    #         )
    #
    # def _check_soft_references__workflows(self, instance, user):
    #     key = str(instance.uuid)
    #     workflow_names = set()
    #     cond_type_id = condition_handler.CustomFieldConditionHandler.type_id
    #     cf_uuid = instance.custom_field.uuid
    #
    #     for wf in Workflow.objects.all_workflows():
    #         for source_conditions in wf.conditions._conditions_per_source:
    #             for cond in source_conditions['conditions']:
    #                 if (
    #                     cond.type == cond_type_id
    #                     and cond.handler._custom_field_uuid == cf_uuid
    #                     and key in cond.value['values']
    #                 ):
    #                     workflow_names.add(wf.title)
    #
    #     if workflow_names:
    #         raise ConflictError(
    #             gettext(
    #                 'You cannot delete «{item}» because it is used by some '
    #                 'Workflows (in conditions): {workflows}'
    #             ).format(
    #                 item=instance,
    #                 workflows=', '.join(sorted(workflow_names)),
    #             )
    #         )
    #
    # def _check_soft_references(self, instance, user):
    #     self._check_soft_references__efilters(instance=instance, user=user)
    #     self._check_soft_references__workflows(instance=instance, user=user)

    # TODO: factorise with .generics_views.GenericDeletion
    def check_instance_permissions(self, instance, user):
        if instance.custom_field.is_deleted:
            raise ConflictError(gettext('This custom field is deleted.'))

        dcom = DeletionCommand.objects.filter(
            content_type=ContentType.objects.get_for_model(type(instance)),
        ).first()

        if dcom is not None:
            if dcom.job.status == Job.STATUS_OK:
                dcom.job.delete()
            else:
                # TODO: if STATUS_ERROR, show a popup with the errors ?
                raise ConflictError(
                    gettext('A deletion process for a choice already exists.')
                )

        # self._check_soft_references(instance=instance, user=user)
        # TODO: replacement in soft refs instead (only when it's possible?)
        self.check_soft_references(instance=instance, user=user)

    def form_valid(self, form):
        self.object = form.save()

        return render(
            request=self.request,
            template_name=self.job_template_name,
            context={'job': self.object.job},
        )

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs['instance'] = None
        kwargs['choice_to_delete'] = self.object

        return kwargs


class CustomEnumBrickReloading(BricksReloading):
    # permissions = base._PERM
    permissions = CustomEnumsDetail.permissions
    pk_url_kwarg = 'field_id'

    def get_bricks_context(self):
        context = super().get_bricks_context()
        # Not useful to check if it's an enum field, because not a security issue.
        context[CustomEnumsDetail.context_object_name] = get_object_or_404(
            CustomField,
            pk=self.kwargs[self.pk_url_kwarg],
        )

        return context

    def get_brick_ids(self):
        return [bricks.CustomEnumsBrick.id]


class HideDeletedCustomFields(BrickStateExtraDataSetting):
    permissions = CustomEnumsDetail.permissions
    brick_cls = bricks.CustomFieldsBrick
    data_key = BRICK_STATE_HIDE_DELETED_CFIELDS
