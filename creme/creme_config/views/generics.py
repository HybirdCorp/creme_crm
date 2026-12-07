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

import logging

from django.contrib.contenttypes.models import ContentType
from django.core.exceptions import FieldDoesNotExist, PermissionDenied
from django.db.models import DateTimeField  # F
from django.db.transaction import atomic
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils.timezone import now
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

import creme.creme_core.views.bricks as bricks_views
# from creme.creme_core.core.entity_filter import EF_CREDENTIALS, condition_handler
from creme.creme_core.core.exceptions import ConflictError
from creme.creme_core.creme_jobs.deletor import _DeletorType
# from creme.creme_core.models import EntityFilterCondition, Workflow
from creme.creme_core.models import DeletionCommand, Job, JobResult
from creme.creme_core.utils import get_from_POST_or_404
from creme.creme_core.utils.unicode_collation import collator
from creme.creme_core.views import generic
from creme.creme_core.views.generic.order import ReorderInstances
from creme.creme_core.views.utils import json_update_from_widget_response

from ..bricks import SettingsBrick
from ..registry import _AppConfigRegistry, _ModelConfig, config_registry

logger = logging.getLogger(__name__)


def no_deletion_in_progress_or_die(instance):
    if DeletionCommand.objects.filter(
        content_type=ContentType.objects.get_for_model(type(instance)),
        pk_to_delete=str(instance.pk),
    ):
        raise ConflictError(gettext('This object is being deleted.'))


class AppRegistryMixin:
    app_name_url_kwarg = 'app_name'
    config_registry = config_registry

    def get_app_registry(self) -> _AppConfigRegistry:
        try:
            app_registry = self.app_registry  # NOQA
        except AttributeError:
            app_name = self.kwargs[self.app_name_url_kwarg]
            self.request.user.has_perm_to_admin_or_die(app_name)

            try:
                app_registry = self.config_registry.get_app_registry(app_name)
            except LookupError as e:
                raise Http404(f'Invalid app [{e}]') from e

            self.app_registry = app_registry

        return app_registry


class ModelConfMixin(AppRegistryMixin):
    model_name_url_kwarg = 'model_name'

    def get_model_conf(self) -> _ModelConfig:
        try:
            mconf = self.model_conf  # NOQA
        except AttributeError:
            model_name = self.kwargs[self.model_name_url_kwarg]

            for modelconf in self.get_app_registry().models():
                if modelconf.model_name == model_name:
                    self.model_conf = mconf = modelconf
                    break
            else:
                raise Http404('Unknown model')

        return mconf


class GenericCreation(ModelConfMixin, generic.CremeModelCreationPopup):
    template_name = 'creme_core/generics/form/add-popup.html'
    submit_label = _('Save')

    def get_form_class(self):
        creator = self.get_model_conf().creator

        if not creator.enable_func(user=self.request.user):
            raise ConflictError('This model has been disabled for creation.')

        if creator.url_name is not None:
            raise ConflictError('This model does not use this creation view.')

        return creator.form_class

    def get_title(self):
        model = self.get_model_conf().model
        title = getattr(model, 'creation_label', None)

        return (
            title
            if title is not None else
            gettext('New value: {model}').format(model=model._meta.verbose_name)
        )

    def get_submit_label(self):
        return (
            getattr(self.get_model_conf().model, 'save_label', None)
            or super().get_submit_label()
        )


class FromWidgetCreation(GenericCreation):
    def form_valid(self, form):
        super().form_valid(form=form)

        return json_update_from_widget_response(
            form.update_from_widget_response_data()
            if callable(getattr(form, 'update_from_widget_response_data', None)) else
            form.instance
        )


class GenericEdition(ModelConfMixin, generic.CremeModelEditionPopup):
    template_name = 'creme_core/generics/form/edit-popup.html'

    def check_instance_permissions(self, instance, user):
        super().check_instance_permissions(instance=instance, user=user)
        no_deletion_in_progress_or_die(instance)

    def get_form_class(self):
        editor = self.get_model_conf().editor

        if not editor.enable_func(instance=self.object, user=self.request.user):
            raise ConflictError(gettext('Edition is disabled for this instance.'))

        if editor.url_name is not None:
            raise ConflictError('This model does not use this edition view.')

        return editor.form_class

    def get_queryset(self):
        return self.get_model_conf().model._default_manager.all()


class ModelPortal(ModelConfMixin, generic.BricksView):
    template_name = 'creme_config/generics/model-portal.html'

    # NB: this order fixing does NOT work with more complex use cases like
    #     ActivitySubTypes which have naturally not consecutive orders.
    #     Orders are fixed by the reordering view
    # def fix_orders(self):
    #     model = self.get_model_conf().model
    #     meta = model._meta
    #
    #     try:
    #         order_field = meta.get_field('order')
    #     except FieldDoesNotExist:
    #         pass
    #     else:
    #         ordering = meta.ordering
    #
    #         if ordering and ordering[0] == 'order' and \
    #            isinstance(order_field, IntegerField):
    #             for order, instance in enumerate(
    #                 model._default_manager.order_by('order', 'pk'),
    #                 start=1,
    #             ):
    #                 if order != instance.order:
    #                     logger.warning(
    #                         'Fix an order problem in model %s (%s)',
    #                         model, instance,
    #                     )
    #                     instance.order = order
    #                     instance.save(force_update=True, update_fields=('order',))

    def get_bricks(self):
        return {'main': [self.get_model_conf().get_brick()]}

    def get_bricks_reload_url(self):
        return reverse(
            'creme_config__reload_model_brick',
            args=(
                self.get_app_registry().name,
                self.get_model_conf().model_name,
            ),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        # self.fix_orders()

        app_registry = self.get_app_registry()
        model_conf = self.get_model_conf()

        context['model'] = model_conf.model
        context['app_name'] = app_registry.name
        context['app_verbose_name'] = app_registry.verbose_name

        return context


class GenericDisabling(ModelConfMixin, generic.CheckedView):
    permissions = ''  # The model can belong to different apps
    pk_url_kwarg = 'object_id'
    action_arg = 'action'

    def post(self, *args, **kwargs):
        disablor = self.get_model_conf().disablor
        if disablor.url_name is not None:
            raise ConflictError('This model does not use this disabling view.')

        model = disablor.model

        try:
            disabled_f = model._meta.get_field('disabled')
        except FieldDoesNotExist as e:
            raise ConflictError('This model has no "disabled" field.') from e
        else:
            # TODO: unit test
            if not isinstance(disabled_f, DateTimeField):
                raise ConflictError('This model has no "disabled" field.')

        request = self.request

        with atomic():
            instance = get_object_or_404(
                model.objects.select_for_update(), pk=kwargs[self.pk_url_kwarg],
            )

            if not disablor.enable_func(instance=instance, user=request.user):
                raise ConflictError(
                    gettext('Disabling is not possible for this instance.')
                )

            action = get_from_POST_or_404(request.POST, self.action_arg)
            match action:
                case 'disable':
                    if instance.disabled is None:
                        instance.disabled = now()
                        instance.save(update_fields=['disabled'])

                case 'enable':
                    no_deletion_in_progress_or_die(instance)

                    if instance.disabled:
                        instance.disabled = None
                        instance.save(update_fields=['disabled'])

                case _:
                    raise Http404(f'Invalid action: {action}')

        return HttpResponse()


# class GenericDeletion(ModelConfMixin, generic.CremeModelEditionPopup):
class GenericDeletion(ModelConfMixin,
                      generic.CremeDeletionMixin,
                      generic.CremeModelEditionPopup):
    template_name = 'creme_core/generics/blockform/delete-popup.html'
    job_template_name = 'creme_config/deletion-job-popup.html'

    title = _('Replace & delete «{object}»')

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context['help_message'] = _(
            'The deleted value can be replaced in existing entities by another value. '
            'If a field cannot be empty, you must choose a replacing value.'
        )

        return context

    # def _check_soft_references__efilters(self, instance, user):
    #     try:
    #         key = instance.portable_key()
    #     except AttributeError:
    #         pass
    #     else:
    #         model = type(instance)
    #         efilter_names = set()
    #
    #         for cond in EntityFilterCondition.objects.filter(
    #             filter__filter_type=EF_CREDENTIALS,
    #             type=condition_handler.RegularFieldConditionHandler.type_id,
    #             value__values__regex=f'"{key}"',
    #         ).annotate(filter_name=F('filter__name')):
    #             last_field = cond.handler.field_info[-1]
    #             if last_field.is_relation and issubclass(last_field.related_model, model):
    #                 efilter_names.add(cond.filter_name)
    #
    #         if efilter_names:
    #             raise ConflictError(
    #                 gettext(
    #                     'You cannot delete «{item}» because it is used by some '
    #                     'credentials filters: {filters}'
    #                 ).format(
    #                     item=instance,
    #                     filters=', '.join(sorted(efilter_names)),
    #                 )
    #             )
    #
    # def _check_soft_references__workflows(self, instance, user):
    #     try:
    #         key = instance.portable_key()
    #     except AttributeError:
    #         pass
    #     else:
    #         model = type(instance)
    #         workflow_names = set()
    #         cond_type_id = condition_handler.RegularFieldConditionHandler.type_id
    #
    #         for wf in Workflow.objects.all_workflows():
    #             for source_conditions in wf.conditions._conditions_per_source:
    #                 for cond in source_conditions['conditions']:
    #                     if cond.type == cond_type_id:
    #                         last_field = cond.handler.field_info[-1]
    #                         if (
    #                             last_field.is_relation
    #                             and issubclass(last_field.related_model, model)
    #                             and key in cond.value['values']
    #                         ):
    #                             workflow_names.add(wf.title)
    #
    #         if workflow_names:
    #             raise ConflictError(
    #                 gettext(
    #                     'You cannot delete «{item}» because it is used by some '
    #                     'Workflows (in conditions): {workflows}'
    #                 ).format(
    #                     item=instance,
    #                     workflows=', '.join(sorted(workflow_names)),
    #                 )
    #             )
    #
    # def _check_soft_references(self, instance, user):
    #     self._check_soft_references__efilters(instance=instance, user=user)
    #     self._check_soft_references__workflows(instance=instance, user=user)

    def check_instance_permissions(self, instance, user):
        if not getattr(instance, 'is_custom', True):
            raise ConflictError('Can not delete (is not custom)')

        dcom = DeletionCommand.objects.filter(
            content_type=ContentType.objects.get_for_model(type(instance)),
        ).first()

        if dcom is not None:
            if dcom.job.status == Job.STATUS_OK:
                dcom.job.delete()
            else:
                # TODO: if STATUS_ERROR, show a popup with the errors ?
                raise ConflictError(
                    gettext(
                        'A deletion process for an instance of «{model}» already exists.'
                    ).format(model=type(instance)._meta.verbose_name)
                )

        # self._check_soft_references(instance=instance, user=user)
        # TODO: replace in credentials filters and workflows too (but refuse to
        #       replace by NULL in these 2 use cases) (so, move code to the form)
        self.check_soft_references(instance=instance, user=user)

    def get_form_class(self):
        deletor = self.get_model_conf().deletor

        if not deletor.enable_func(instance=self.object, user=self.request.user):
            raise ConflictError(gettext('Deletion is disabled for this instance.'))

        if deletor.url_name is not None:
            raise ConflictError('This model does not use this deletion view.')

        return deletor.form_class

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
        kwargs['instance_to_delete'] = self.object

        return kwargs

    def get_queryset(self):
        return self.get_model_conf().model._default_manager.all()


class DeletorEnd(generic.CheckedView):
    permissions = ''  # The model can belong to different apps
    job_id_url_kwarg = 'job_id'

    def post(self, request, *args, **kwargs):
        job = get_object_or_404(
            Job,
            id=kwargs[self.job_id_url_kwarg],
            type_id=_DeletorType.id,
        )

        if job.user != request.user:
            raise PermissionDenied('You can only terminate your deletion jobs.')

        if not job.is_finished:
            raise ConflictError('A non finished job cannot be terminated.')

        jresult = JobResult.objects.filter(job=job).first()

        if jresult is not None:
            messages = jresult.messages

            raise ConflictError(
                gettext('Error. Please contact your administrator.')
                if messages is None else
                '\n'.join(messages)
            )

        job.delete()

        return HttpResponse()


# class Reorder(generic.base.PermissionsMixin, ModelConfMixin, ReorderInstances):
class Reorder(ModelConfMixin, ReorderInstances):
    permissions = ''  # Depends on app

    # def dispatch(self, request, *args, **kwargs):
    #     user = request.user
    #
    #     if not user.is_authenticated:
    #         return self.handle_not_logged()
    #
    #     self.check_view_permissions(user=user)
    #
    #     return super().dispatch(request, *args, **kwargs)

    def get_queryset(self):
        return self.get_model_conf().model._default_manager.all()


class AppPortal(AppRegistryMixin, generic.BricksView):
    template_name = 'creme_config/generics/app-portal.html'

    def get_bricks(self):
        # return {'main': [*self.get_app_registry().bricks]}
        return {
            'main': [
                SettingsBrick(),  # TODO: pass argument "app_name"?
                *self.get_app_registry().bricks],  # Bricks registered in config
        }

    def get_bricks_reload_url(self):
        return reverse(
            'creme_config__reload_app_bricks',
            args=(self.get_app_registry().name,),
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)

        app_registry = self.get_app_registry()
        context['app_name'] = app_registry.name
        context['app_verbose_name'] = app_registry.verbose_name
        context['app_config'] = self.get_model_configs(app_registry)

        return context

    def get_model_configs(self, app_registry):
        # NB: list -> get the length in the template
        model_configs = [*app_registry.models()]
        sort_key = collator.sort_key

        model_configs.sort(
            key=lambda model_conf: sort_key(str(model_conf.verbose_name_plural)),
        )

        return model_configs


class ModelBrickReloading(ModelConfMixin, bricks_views.BricksReloading):
    def get_bricks(self):
        return [self.get_model_conf().get_brick()]


class AppBricksReloading(AppRegistryMixin, bricks_views.BricksReloading):
    def get_bricks(self):
        bricks = []
        app_registry = self.get_app_registry()

        for brick_id in self.get_brick_ids():
            # TODO: automatically register <SettingsBrick> for all apps?
            if brick_id == SettingsBrick.id:
                brick = SettingsBrick()
            else:
                # TODO: cache for <app_registry.bricks> ?
                for registered_brick in app_registry.bricks:
                    if brick_id == registered_brick.id:
                        brick = registered_brick
                        break
                else:
                    raise Http404(f'Invalid brick id "{brick_id}"')

            bricks.append(brick)

        return bricks

    def get_bricks_context(self):
        context = super().get_bricks_context()
        context['app_name'] = self.get_app_registry().name

        return context
