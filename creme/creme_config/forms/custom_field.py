################################################################################
#    Creme is a free/open-source Customer Relationship Management software
#    Copyright (C) 2010-2026  Hybird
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

from collections import Counter
from functools import partial

from django import forms
from django.core.exceptions import ValidationError
from django.db.models.aggregates import Max
from django.forms.widgets import Textarea
from django.utils.translation import gettext
from django.utils.translation import gettext_lazy as _

import creme.creme_core.forms.fields as core_fields
from creme.creme_core.core.deletion import FixedValueReplacer
from creme.creme_core.core.value_maker import NoneMaker
from creme.creme_core.creme_jobs import deletor_type
from creme.creme_core.forms import CremeModelForm, FieldBlockManager
from creme.creme_core.forms.widgets import DynamicSelect
from creme.creme_core.models import DeletionCommand, Job
from creme.creme_core.models.custom_field import (
    _TABLES,
    CustomField,
    CustomFieldEnumValue,
)


class CustomFieldMainStep(CremeModelForm):
    content_type = core_fields.EntityCTypeChoiceField(
        label=_('Related resource'),
        help_text=_(
            'The other custom fields for this type of resource will be chosen '
            'by editing the configuration'
        ),
        widget=DynamicSelect({'autocomplete': True}),
    )
    field_type = forms.TypedChoiceField(
        label=_('Type of field'), coerce=int,
        choices=[(i, klass.verbose_name) for i, klass in _TABLES.items()],
    )

    error_messages = {
        'duplicated_name': _('There is already a custom field with this name.'),
    }

    class Meta(CremeModelForm.Meta):
        model = CustomField
        # exclude = ('is_required',)
        exclude = ('requirement_mode',)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)

        if self.instance.content_type_id:
            del self.fields['content_type']
        else:
            used_ct_ids = {
                *CustomField.objects
                            .exclude(is_deleted=True)
                            .values_list('content_type_id', flat=True)
            }
            ct_field = self.fields['content_type']
            ct_field.ctypes = (ct for ct in ct_field.ctypes if ct.id not in used_ct_ids)

    def clean_name(self):
        name = self.cleaned_data['name']

        if CustomField.objects.filter(
            content_type=self.instance.content_type, name=name,
        ).exists():
            raise ValidationError(
                self.error_messages['duplicated_name'], code='duplicated_name',
            )

        return name

    def save(self, commit=False, *args, **kwargs):
        return super().save(*args, **kwargs) if commit else self.instance


class CustomFieldConstraintsStep(CremeModelForm):
    class Meta(CremeModelForm.Meta):
        model = CustomField
        # fields = ('is_required',)
        fields = ('requirement_mode',)

    error_messages = {
        'duplicated_choice': _('The choice «{}» is duplicated.'),
    }
    blocks = FieldBlockManager({
        'id': 'main', 'label': _('Constraints'), 'fields': '*',
    })

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        default_value_f = self.instance.value_class.get_default_value_formfield(
            label=_('Default value'), required=False,
            help_text=_('The default value is used as initial value in the creation forms'),
        )
        if default_value_f:
            self.fields['default_value'] = default_value_f

        # TODO: extensible constraint system?
        self._choices = ()
        if self.instance.field_type in (CustomField.ENUM, CustomField.MULTI_ENUM):
            self.fields['is_ordered'] = forms.BooleanField(
                label=_('Are choices ordered?'),
                help_text=_('If true, you can set the order of choices in the configuration'),
                required=False,
            )
            # TODO: need better widget
            self.fields['enum_values'] = forms.CharField(
                widget=Textarea(),
                label=_('Available choices'),
                help_text=_('Give the possible choices (one per line)'),
            )

    def clean(self):
        cdata = super().clean()

        if not self._errors:
            self.instance.default_value = cdata.get('default_value') or None

            enum_values = cdata.get('enum_values')
            if enum_values:
                choices = enum_values.splitlines()

                max_choice, max_count = Counter(choices).most_common(1)[0]
                if max_count > 1:
                    self.add_error(
                        'enum_values',
                        self.error_messages['duplicated_choice'].format(max_choice),
                    )

                self._choices = choices

        return cdata

    def save(self, *args, **kwargs):
        instance = self.instance
        cdata = self.cleaned_data
        instance.is_ordered = cdata.get('is_ordered', False)

        maker = cdata.get('default_value')
        if maker is not None:
            instance.default_value_maker = maker

        super().save(*args, **kwargs)
        choices = self._choices

        if choices:
            create_enum_value = partial(
                CustomFieldEnumValue.objects.create, custom_field=instance,
            )

            for order, enum_value in enumerate(choices):
                create_enum_value(value=enum_value, order=order)

        return instance


class CustomFieldEditionForm(CremeModelForm):
    # TODO: factorise
    error_messages = {
        'duplicated_name': _('There is already a custom field with this name.'),
    }

    class Meta:
        model = CustomField
        # fields = ('name', 'is_required', 'description')
        fields = ('name', 'requirement_mode', 'description')

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        instance = self.instance
        default_value_f = instance.value_class.get_default_value_formfield(
            label=_('Default value'), required=False,
            help_text=_('The default value is used as initial value in the creation forms'),
            initial=instance.default_value_maker,
        )
        if default_value_f:
            self.fields['default_value'] = default_value_f

        if instance.field_type in (CustomField.ENUM, CustomField.MULTI_ENUM):
            self.fields['is_ordered'] = forms.BooleanField(
                label=_('Are choices ordered?'),
                help_text=_('If true, you can set the order of choices in the configuration'),
                required=False,
                initial=instance.is_ordered,
            )

    def clean_name(self):
        name = self.cleaned_data['name']
        instance = self.instance

        if CustomField.objects.filter(
            content_type=instance.content_type, name=name,
        ).exclude(id=instance.id).exists():
            raise ValidationError(
                self.error_messages['duplicated_name'], code='duplicated_name',
            )

        return name

    def save(self, *args, **kwargs):
        instance = self.instance
        cdata = self.cleaned_data
        instance.default_value_maker = cdata.get('default_value') or NoneMaker()
        instance.is_ordered = cdata.get('is_ordered', False)

        super().save(*args, **kwargs)

        return instance


class BaseCustomEnumAddingForm(CremeModelForm):
    # TODO: factorise
    error_messages = {
        'duplicated_choice': _('The choice «{}» is duplicated.'),
    }

    class Meta:
        model = CustomField
        fields = ()

    def raise_duplicated_choice(self, choice):
        raise ValidationError(
            self.error_messages['duplicated_choice'].format(choice),
            code='duplicated_choice',
        )


class CustomEnumAddingForm(BaseCustomEnumAddingForm):
    choice = forms.CharField(label=gettext('New choice'))

    def clean_choice(self):
        choice = self.cleaned_data['choice']

        if CustomFieldEnumValue.objects.filter(
            custom_field=self.instance,
            value=choice,
        ).exists():
            self.raise_duplicated_choice(choice)

        return choice

    def save(self):
        # cfield = super().save()  NOPE
        # TODO: sub-query?
        max_order = CustomFieldEnumValue.objects.filter(
            custom_field=self.instance,
        ).aggregate(Max('order')).get('order__max')
        enum_value = CustomFieldEnumValue.objects.create(
            custom_field=self.instance,
            value=self.cleaned_data['choice'],
            order=0 if max_order is None else max_order + 1,
        )

        return enum_value


class CustomEnumsAddingForm(BaseCustomEnumAddingForm):
    choices = forms.CharField(
        widget=Textarea(),
        label=gettext('New choices of the list'),
        help_text=gettext('Give the new possible choices (one per line).'),
    )

    def clean_choices(self):
        choices = self.cleaned_data['choices'].splitlines()

        # TODO: factorise ??
        max_choice, max_count = Counter(choices).most_common(1)[0]
        if max_count > 1:
            self.raise_duplicated_choice(max_choice)

        existing = CustomFieldEnumValue.objects.filter(
            custom_field=self.instance,
            value__in=choices,
        ).first()
        if existing:
            self.raise_duplicated_choice(existing)

        return choices

    def save(self):
        # cfield = super().save()  NOPE
        cfield = self.instance

        # TODO: factorise
        max_order = CustomFieldEnumValue.objects.filter(
            custom_field=cfield,
        ).aggregate(Max('order')).get('order__max')
        order = 0 if max_order is None else max_order + 1

        CustomFieldEnumValue.objects.bulk_create([
            CustomFieldEnumValue(
                custom_field=cfield,
                value=enum_value,
                order=enum_order,
            ) for enum_order, enum_value in enumerate(
                self.cleaned_data['choices'], start=order,
            )
        ])

        return cfield


class CustomEnumEditionForm(CremeModelForm):
    class Meta:
        model = CustomFieldEnumValue
        fields = ('value', )


# TODO: manage replacement in EntityFilterConditions & WorkFlows' conditions too
class CustomEnumDeletionForm(CremeModelForm):
    class Meta:
        model = DeletionCommand
        fields = ()

    def __init__(self, choice_to_delete, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.choice_to_delete = choice_to_delete

        if choice_to_delete.custom_field.value_class.objects.filter(
            value=choice_to_delete
        ).exists():
            self.fields['to_choice'] = forms.ModelChoiceField(
                label=_('Choose a choice to transfer to'),
                help_text=_(
                    'The selected choice will replace the deleted one '
                    'in entities which use it.'
                ),
                required=False,
                queryset=CustomFieldEnumValue.objects.filter(
                    custom_field=choice_to_delete.custom_field,
                ).exclude(id=choice_to_delete.id),
            )
        else:
            self.fields['info'] = core_fields.ReadonlyMessageField(
                label=_('Information'),
                initial=gettext(
                    'This choice is not used by any entity, you can delete it safely.'
                ),
            )

    def save(self, *args, **kwargs):
        instance = self.instance
        instance.instance_to_delete = choice_to_delete = self.choice_to_delete
        cf_value_model = choice_to_delete.custom_field.value_class

        replacement = self.cleaned_data.get('to_choice')
        if replacement:
            instance.replacers = [
                FixedValueReplacer(
                    model_field=cf_value_model._meta.get_field('value'),
                    value=replacement,
                )
            ]
        instance.total_count = cf_value_model.objects.filter(
            value=choice_to_delete,
        ).count()
        instance.job = Job.objects.create(
            type_id=deletor_type.id, user=self.user,
        )

        return super().save(*args, **kwargs)
