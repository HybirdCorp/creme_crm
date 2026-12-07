from decimal import Decimal
from functools import partial
from json import dumps as json_dump
from unittest.mock import patch

from django.contrib.contenttypes.models import ContentType
from django.urls import reverse
from django.utils.translation import gettext as _
from parameterized import parameterized

from creme.billing import bricks
from creme.billing.constants import REL_SUB_HAS_LINE, REL_SUB_LINE_RELATED_ITEM
from creme.creme_core.models import FakeOrganisation, Vat
from creme.creme_core.tests.views import base
from creme.persons.models import Contact, Organisation
from creme.persons.tests.base import skipIfCustomOrganisation
from creme.products.models import Product, Service, SubCategory
from creme.products.tests.base import skipIfCustomProduct, skipIfCustomService

from ..base import (
    Invoice,
    ProductLine,
    ServiceLine,
    _BillingTestCase,
    skipIfCustomInvoice,
    skipIfCustomProductLine,
    skipIfCustomServiceLine,
)


@skipIfCustomOrganisation
@skipIfCustomInvoice
class MiscLineViewsTestCase(base.BrickTestCaseMixin,
                            base.MassImportBaseTestCaseMixin,
                            _BillingTestCase):
    @skipIfCustomProductLine
    @skipIfCustomServiceLine
    def test_list_views(self):
        user = self.login_as_root_and_get()

        source, target = self.create_orgas(user=user)

        invoice1 = self.create_invoice(user=user, source=source, target=target, name='Invoice01')
        invoice2 = self.create_invoice(user=user, source=source, target=target, name='Invoice02')

        create_pline = partial(ProductLine.objects.create, user=user)
        pline1 = create_pline(related_document=invoice1, on_the_fly_item='FlyP1')
        pline2 = create_pline(related_document=invoice2, on_the_fly_item='FlyP2')

        create_sline = partial(ServiceLine.objects.create, user=user)
        sline1 = create_sline(related_document=invoice1, on_the_fly_item='FlyS1')
        sline2 = create_sline(related_document=invoice2, on_the_fly_item='FlyS2')

        # ---------------------------------------------------------------------
        product_response = self.assertGET200(reverse('billing__list_product_lines'))

        with self.assertNoException():
            plines_page = product_response.context['page_obj']

        self.assertEqual(2, plines_page.paginator.count)

        self.assertIn(pline1, plines_page.object_list)
        self.assertIn(pline2, plines_page.object_list)

        # ---------------------------------------------------------------------
        service_response = self.assertGET200(reverse('billing__list_service_lines'))

        with self.assertNoException():
            slines_page = service_response.context['page_obj']

        self.assertEqual(2, slines_page.paginator.count)

        self.assertIn(sline1, slines_page.object_list)
        self.assertIn(sline2, slines_page.object_list)

    @skipIfCustomProduct
    @skipIfCustomProductLine
    def test_listviews__related_to_deleted(self):
        user = self.login_as_root_and_get()

        source, target = self.create_orgas(user=user)

        product1 = self.create_product(user=user, name='Product #1')
        product2 = self.create_product(user=user, name='Deleted Product')
        product2.trash()

        create_invoice = partial(
            self.create_invoice, user=user, source=source, target=target,
        )
        invoice1 = create_invoice(name='Invoice01')
        invoice2 = create_invoice(name='Invoice02')
        invoice3 = create_invoice(name='Invoice03')
        invoice3.trash()

        create_pline = partial(ProductLine.objects.create, user=user)
        pline11 = create_pline(related_document=invoice1, on_the_fly_item='FlyP1')
        pline12 = create_pline(related_document=invoice1, related_item=product1)
        pline13 = create_pline(related_document=invoice1, related_item=product2)
        pline21 = create_pline(related_document=invoice2, on_the_fly_item='FlyP2')
        pline31 = create_pline(related_document=invoice3, related_item=product1)

        response = self.assertGET200(reverse('billing__list_product_lines'))

        with self.assertNoException():
            plines_page = response.context['page_obj']

        self.assertEqual(4, plines_page.paginator.count)

        lines = plines_page.object_list
        self.assertIn(pline11, lines)
        self.assertIn(pline12, lines)
        self.assertIn(pline13, lines)
        self.assertIn(pline21, lines)
        self.assertNotIn(pline31, lines)

    @skipIfCustomProductLine
    @skipIfCustomServiceLine
    def test_mass_import(self):
        self.login_as_root()
        self.assertGET404(self._build_import_url(ServiceLine))
        self.assertGET404(self._build_import_url(ProductLine))

    @skipIfCustomProductLine
    def test_inner_edition(self):
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001', discount=0)[0]
        pline = ProductLine.objects.create(
            user=user, unit_price=Decimal('10'),
            vat_value=Vat.objects.default(),
            related_document=invoice,
            on_the_fly_item='Flyyyyy',
            comment='I believe',
        )

        build_uri = self.build_inneredit_uri
        field_name = 'comment'
        uri = build_uri(pline, field_name)
        self.assertGET200(uri)

        comment = pline.comment + ' I can flyyy'
        response = self.client.post(uri, data={field_name:  comment})
        self.assertNoFormError(response)
        self.assertEqual(comment, self.refresh(pline).comment)

        self.assertGET404(build_uri(pline, 'on_the_fly_item'))


@skipIfCustomOrganisation
@skipIfCustomInvoice
class LinesCreationTestCase(base.BrickTestCaseMixin, _BillingTestCase):
    @skipIfCustomProduct
    def test_product(self):
        "Use default discounts."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(name='Invoice001', user=self.create_user())[0]
        url = reverse('billing__create_product_lines', args=(invoice.id,))
        response1 = self.assertGET200(url)
        self.assertTemplateUsed(response1, 'creme_core/generics/blockform/add-popup.html')

        context = response1.context
        self.assertEqual(
            _('Add one or more product to «{entity}»').format(entity=invoice),
            context.get('title'),
        )
        self.assertEqual(_('Save the lines'), context.get('submit_label'))

        # ---
        self.assertFalse(invoice.get_lines(ServiceLine))

        # product1 = self.create_product(user=user, default_discount=Decimal('20'))
        product1 = self.create_product(
            user=user, unit_price=Decimal('5'), default_discount=Decimal('20'),
        )
        # product2 = self.create_product(user=user)
        product2 = self.create_product(
            user=user, unit_price=Decimal('8.50'), default_discount=Decimal('10'),
        )
        vat = Vat.objects.get_or_create(value=Decimal('5.5'))[0]
        quantity = 2
        self.assertNoFormError(self.client.post(
            url,
            data={
                'items': self.formfield_value_multi_creator_entity(product1, product2),
                'quantity': quantity,
                'vat': vat.id,
                # 'discount_value': Decimal('20'),
            },
        ))

        invoice = self.refresh(invoice)  # Refresh lines cache
        lines = invoice.get_lines(ProductLine)
        self.assertEqual(2, len(lines))

        line1, line2 = lines
        self.assertEqual(quantity, line1.quantity)
        self.assertEqual(quantity, line2.quantity)
        self.assertEqual(product1.unit_price, line1.unit_price)
        self.assertEqual(product2.unit_price, line2.unit_price)
        # self.assertEqual(Decimal('20'), line1.discount)
        self.assertEqual(product1.default_discount, line1.discount)
        # self.assertEqual(Decimal('20'), line2.discount)
        self.assertEqual(product2.default_discount, line2.discount)
        self.assertEqual(ProductLine.Discount.PERCENT, line1.discount_unit)
        self.assertEqual(ProductLine.Discount.PERCENT, line2.discount_unit)
        self.assertHaveRelation(subject=invoice, type=REL_SUB_HAS_LINE,          object=line1)
        self.assertHaveRelation(subject=invoice, type=REL_SUB_HAS_LINE,          object=line2)
        self.assertHaveRelation(subject=line1,   type=REL_SUB_LINE_RELATED_ITEM, object=product1)
        self.assertHaveRelation(subject=line2,   type=REL_SUB_LINE_RELATED_ITEM, object=product2)

        # self.assertEqual(Decimal('3.2'),  invoice.total_no_vat)  # 2 * 0.8 + 2 * 0.8
        # 2 * 5.0 * (1.0 - 0.2) + 2 * 8.50 * (1.0 - 0.1)
        self.assertEqual(Decimal('23.30'), invoice.total_no_vat)
        # self.assertEqual(Decimal('3.38'), invoice.total_vat)  # 3.2 * 1.055
        self.assertEqual(Decimal('24.58'), invoice.total_vat)  # 23.30 * 1.055

        self.assertEqual(Product, line1.related_item_class())

        # ---
        detail_url = invoice.get_absolute_url()
        self.assertEqual(detail_url, line1.get_absolute_url())

        response3 = self.assertGET200(detail_url)
        brick_node = self.get_brick_node(
            self.get_html_tree(response3.content),
            brick=bricks.ProductLinesBrick,
        )
        self.assertBrickTitleEqual(
            brick_node,
            count=2, title='{count} Product', plural_title='{count} Products',
        )

    @skipIfCustomService
    def test_service(self):
        "Force discount."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(name='Invoice001', user=self.create_user())[0]
        url = reverse('billing__create_service_lines', args=(invoice.id,))
        self.assertGET200(url)
        response1 = self.assertGET200(url)
        self.assertTemplateUsed(response1, 'creme_core/generics/blockform/add-popup.html')

        context = response1.context
        self.assertEqual(
            _('Add one or more service to «{entity}»').format(entity=invoice),
            context.get('title'),
        )
        self.assertEqual(_('Save the lines'), context.get('submit_label'))

        with self.assertNoException():
            discount_f = context['form'].fields['discount']
            sub_decimal_f = discount_f.fields[1]
            max_value = sub_decimal_f.max_value
            min_value = sub_decimal_f.min_value
        self.assertEqual(Decimal('100'), max_value)
        self.assertEqual(Decimal('0'),   min_value)

        # ---
        with self.assertRaises(AssertionError):
            invoice.get_lines(Service)

        # service1 = self.create_service(user=user)
        # service2 = self.create_service(user=user)
        service1 = self.create_service(
            user=user, unit_price=Decimal('4.30'), default_discount=Decimal('20'),
        )
        service2 = self.create_service(
            user=user, unit_price=Decimal('7.50'), default_discount=Decimal('15'),
        )

        vat = Vat.objects.get_or_create(value=Decimal('19.6'))[0]
        quantity = 2
        self.assertNoFormError(self.client.post(
            url,
            data={
                'items': self.formfield_value_multi_creator_entity(service1, service2),
                'quantity': quantity,
                'vat': vat.id,

                # 'discount_value': Decimal('10'),
                'discount_0': True,
                'discount_1': Decimal('10'),
            },
        ))

        invoice = self.refresh(invoice)  # Refresh lines cache
        lines = invoice.get_lines(ServiceLine)
        self.assertEqual(2, len(lines))

        line0 = lines[0]
        line1 = lines[1]
        self.assertEqual(quantity, line0.quantity)
        self.assertEqual(quantity, line1.quantity)
        self.assertHaveRelation(subject=invoice, type=REL_SUB_HAS_LINE,          object=line0)
        self.assertHaveRelation(subject=invoice, type=REL_SUB_HAS_LINE,          object=line1)
        self.assertHaveRelation(subject=line0,   type=REL_SUB_LINE_RELATED_ITEM, object=service1)
        self.assertHaveRelation(subject=line1,   type=REL_SUB_LINE_RELATED_ITEM, object=service2)

        # self.assertEqual(Decimal('21.6'),  invoice.total_no_vat)  # 2 * 5.4 + 2 * 5.4
        # (2 * 4.30 + 2 * 7.50) * (1.0 - 0.1)
        self.assertEqual(Decimal('21.24'),  invoice.total_no_vat)
        # self.assertEqual(Decimal('25.84'), invoice.total_vat)  # 21.6 * 1.196
        self.assertEqual(Decimal('25.41'), invoice.total_vat)  # 21.24 * 1.196

        self.assertEqual(Service, line0.related_item_class())

        # ---
        detail_url = invoice.get_absolute_url()
        self.assertEqual(detail_url, line0.get_absolute_url())

        response3 = self.assertGET200(detail_url)
        brick_node = self.get_brick_node(
            self.get_html_tree(response3.content),
            brick=bricks.ServiceLinesBrick,
        )
        self.assertBrickTitleEqual(
            brick_node,
            count=2, title='{count} Service', plural_title='{count} Services',
        )

    def test_regular_user(self):
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'], creatable_models=[Invoice],
        )
        self.add_credentials(user.role, all='*')

        invoice = self.create_invoice_n_orgas(name='Invoice001', user=self.get_root_user())[0]
        self.assertGET200(reverse('billing__create_product_lines', args=(invoice.id,)))
        self.assertGET200(reverse('billing__create_service_lines', args=(invoice.id,)))

    def test_link_perms(self):
        "LINK creds are needed."
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'], creatable_models=[Invoice],
        )
        self.add_credentials(user.role, all='!LINK')
        self.add_credentials(user.role, all='*', model=Organisation)

        invoice = self.create_invoice_n_orgas(name='Invoice001', user=self.get_root_user())[0]
        self.assertGET403(reverse('billing__create_product_lines', args=(invoice.id,)))
        self.assertGET403(reverse('billing__create_service_lines', args=(invoice.id,)))

    def test_bad_related(self):
        "Related is not a billing entity."
        user = self.login_as_root_and_get()

        orga = Organisation.objects.create(user=user, name='Acme')
        self.assertGET404(reverse('billing__create_product_lines', args=(orga.id,)))
        self.assertGET404(reverse('billing__create_service_lines', args=(orga.id,)))


@skipIfCustomOrganisation
@skipIfCustomInvoice
class AddingToCatalogTestCase(_BillingTestCase):
    @staticmethod
    def _build_add2catalog_url(line):
        return reverse('billing__add_to_catalog', args=(line.id,))

    def test_error(self):
        "Entity is not a line."
        user = self.login_as_root_and_get()
        self.assertGET404(self._build_add2catalog_url(user.linked_contact))

    @skipIfCustomProductLine
    def test_product(self):
        "Convert on the fly product."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        unit_price = Decimal('50.0')
        product_name = 'on the fly product'
        product_line = ProductLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item=product_name, unit_price=unit_price, unit='',
        )
        cat, subcat = self.create_cat_n_subcat()

        url = self._build_add2catalog_url(product_line)
        response1 = self.assertGET200(url)
        self.assertTemplateUsed(response1, 'creme_core/generics/blockform/add-popup.html')

        context = response1.context
        self.assertEqual(
            _('Add this on the fly item to your catalog'),
            context.get('title'),
        )
        self.assertEqual(_('Add to the catalog'), context.get('submit_label'))

        with self.assertNoException():
            subcat_f = response1.context['form'].fields['sub_category']
            enum_choices = subcat_f.enum

        self.assertTrue(subcat_f.required)
        self.assertEqual(Product, enum_choices.field.model)

        # POST ---
        self.assertNoFormError(self.client.post(url, data={"sub_category": subcat.pk}))
        product = self.get_object_or_fail(
            Product,
            user=user,
            name=product_name, unit_price=unit_price,
            category=cat, sub_category=subcat,
        )

        product_line = self.refresh(product_line)
        self.assertIsNone(product_line.on_the_fly_item)
        self.assertHaveRelation(
            subject=product_line, type=REL_SUB_LINE_RELATED_ITEM, object=product,
        )

    @skipIfCustomServiceLine
    def test_service(self):
        "Convert on the fly service."
        user = self.login_as_root_and_get()

        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        unit_price = Decimal('50.0')
        service_name = 'on the fly service'
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item=service_name, unit_price=unit_price, unit='',
        )
        cat, subcat = self.create_cat_n_subcat()

        url = self._build_add2catalog_url(service_line)
        response = self.assertGET200(url)

        enum_choiceset = self.get_form_or_fail(response).fields['sub_category'].enum
        self.assertEqual(enum_choiceset.field.model, Service)

        # Submit new service
        response = self.client.post(
            self._build_add2catalog_url(service_line),
            data={"sub_category": subcat.pk},
        )
        self.assertNoFormError(response)
        self.assertTrue(Service.objects.exists())

        self.get_object_or_fail(
            Service,
            name=service_name,
            unit_price=unit_price,
            user=user,
            category=cat,
            sub_category=subcat,
        )

    @skipIfCustomProductLine
    def test_creation_perms__product(self):
        "On-the-fly + product creation + no creation creds."
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'],
            creatable_models=[Invoice, Contact, Organisation],  # Not 'Product'
        )
        self.add_credentials(user.role, own='*')

        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        product_line = ProductLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0')
        )
        subcat = self.create_cat_n_subcat()[1]
        self.assertPOST403(
            self._build_add2catalog_url(product_line),
            data={"sub_category": subcat.pk},
        )

        self.assertFalse(Product.objects.exists())

    @skipIfCustomServiceLine
    def test_creation_perms__service(self):
        "On-the-fly + service creation + no creation creds."
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'],
            creatable_models=[Invoice, Contact, Organisation],  # Not 'Service'
        )
        self.add_credentials(user.role, own='*')

        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )
        subcat = self.create_cat_n_subcat()[1]
        self.assertPOST403(
            self._build_add2catalog_url(service_line),
            data={"sub_category": subcat.pk},
        )

        self.assertFalse(Service.objects.exists())

    @skipIfCustomProductLine
    def test_already_related__product(self):
        "Already related item product line."
        user = self.login_as_root_and_get()

        product = self.create_product(user=user)
        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        product_line = ProductLine.objects.create(
            user=user, related_document=invoice,
            related_item=product, unit_price=Decimal('50.0')
        )
        subcat = self.create_cat_n_subcat()[1]
        response = self.assertPOST200(
            self._build_add2catalog_url(product_line),
            data={"sub_category": subcat.pk},
        )

        self.assertFormError(
            self.get_form_or_fail(response),
            field=None,
            errors=_(
                'You are not allowed to add this item to the catalog '
                'because it is not on the fly'
            ),
        )
        self.assertEqual(1, Product.objects.count())

    @skipIfCustomServiceLine
    def test_already_related__service(self):
        "Already related item service line."
        user = self.login_as_root_and_get()

        service = self.create_service(user=user)
        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            related_item=service, unit_price=Decimal('50.0'),
        )
        subcat = self.create_cat_n_subcat()[1]
        response = self.assertPOST200(
            self._build_add2catalog_url(service_line),
            data={"sub_category": subcat.pk},
        )

        self.assertFormError(
            self.get_form_or_fail(response),
            field=None,
            errors=_(
                'You are not allowed to add this item to the catalog '
                'because it is not on the fly'
            ),
        )
        self.assertEqual(1, Service.objects.count())


@skipIfCustomOrganisation
@skipIfCustomInvoice
class MultiLinesSavingTestCase(base.BrickTestCaseMixin, _BillingTestCase):
    @staticmethod
    def _build_msave_url(bdocument):
        return reverse('billing__multi_save_lines', args=(bdocument.id,))

    @skipIfCustomServiceLine
    def test_one_edition(self):
        "1 service line updated."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )

        url = self._build_msave_url(invoice)
        self.assertGET405(url)

        name = 'on the fly service updated'
        unit_price = '100.0'
        quantity = '2'
        unit = 'day'
        discount = '20'
        discount_unit = ServiceLine.Discount.PERCENT
        response = self.client.post(
            url,
            data={
                service_line.entity_type_id: json_dump({
                    'service_line_formset-TOTAL_FORMS':       1,
                    'service_line_formset-INITIAL_FORMS':     1,
                    'service_line_formset-MAX_NUM_FORMS':     '',
                    'service_line_formset-0-cremeentity_ptr': service_line.id,
                    'service_line_formset-0-user':            user.id,
                    'service_line_formset-0-on_the_fly_item': name,
                    'service_line_formset-0-unit_price':      unit_price,
                    'service_line_formset-0-quantity':        quantity,
                    'service_line_formset-0-discount':        discount,
                    'service_line_formset-0-discount_unit':   discount_unit,
                    'service_line_formset-0-vat_value':       Vat.objects.all()[1].id,
                    'service_line_formset-0-unit':            unit,
                }),
            },
        )
        self.assertNoFormError(response)
        self.assertEqual(1, ServiceLine.objects.count())

        service_line = self.refresh(service_line)
        self.assertEqual(name,                service_line.on_the_fly_item)
        self.assertEqual(Decimal(unit_price), service_line.unit_price)
        self.assertEqual(Decimal(quantity),   service_line.quantity)
        self.assertEqual(unit,                service_line.unit)
        self.assertEqual(Decimal(discount),   service_line.discount)
        self.assertEqual(discount_unit,       service_line.discount_unit)

    @skipIfCustomProductLine
    def test_one_creation_and_one_deletion(self):
        "1 product line created on the fly and 1 deleted."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        product_line = ProductLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )
        name = 'new on the fly product'
        unit_price = '69.0'
        quantity = '2'
        unit = 'month'
        response = self.client.post(
            self._build_msave_url(invoice),
            data={
                product_line.entity_type_id: json_dump({
                    'product_line_formset-TOTAL_FORMS':       2,
                    'product_line_formset-INITIAL_FORMS':     1,
                    'product_line_formset-MAX_NUM_FORMS':     '',
                    'product_line_formset-0-DELETE':          True,
                    'product_line_formset-0-cremeentity_ptr': product_line.id,
                    'product_line_formset-0-user':            user.id,
                    'product_line_formset-0-on_the_fly_item': 'whatever',
                    'product_line_formset-0-unit_price':      'whatever',
                    'product_line_formset-0-quantity':        'whatever',
                    'product_line_formset-0-discount':        'whatever',
                    'product_line_formset-0-discount_unit':   'whatever',
                    'product_line_formset-0-vat_value':       'whatever',
                    'product_line_formset-0-unit':            'whatever',
                    'product_line_formset-1-user':            user.id,
                    'product_line_formset-1-on_the_fly_item': name,
                    'product_line_formset-1-unit_price':      unit_price,
                    'product_line_formset-1-quantity':        quantity,
                    'product_line_formset-1-discount':        '50.00',
                    'product_line_formset-1-discount_unit':   '1',
                    'product_line_formset-1-vat_value':       Vat.objects.all()[0].id,
                    'product_line_formset-1-unit':            unit,
                }),
            },
        )
        self.assertNoFormError(response)

        product_line = self.get_alone_element(ProductLine.objects.all())
        self.assertEqual(name,                product_line.on_the_fly_item)
        self.assertEqual(Decimal(unit_price), product_line.unit_price)
        self.assertEqual(Decimal(quantity),   product_line.quantity)
        self.assertEqual(unit,                product_line.unit)
        self.assertEqual(1,                   product_line.order)

    @skipIfCustomServiceLine
    def test_credentials_error(self):
        "No CHANGE creds."
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'],
            creatable_models=[Invoice, Contact, Organisation],
        )
        self.add_credentials(user.role, all='!CHANGE')

        invoice  = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )

        response = self.client.post(
            self._build_msave_url(invoice),
            data={
                service_line.entity_type_id: json_dump({
                    'service_line_formset-TOTAL_FORMS':       1,
                    'service_line_formset-INITIAL_FORMS':     1,
                    'service_line_formset-MAX_NUM_FORMS':     '',
                    'service_line_formset-0-cremeentity_ptr': service_line.id,
                    'service_line_formset-0-user':            user.id,
                    'service_line_formset-0-on_the_fly_item': 'on the fly service updated',
                    'service_line_formset-0-unit_price':      '100.0',
                    'service_line_formset-0-quantity':        '2',
                    'service_line_formset-0-discount':        '20',
                    'service_line_formset-0-discount_unit':   '1',
                    'service_line_formset-0-vat_value':       Vat.objects.all()[0].id,
                    'service_line_formset-0-unit':            'day',
                }),
            },
        )
        self.assertContains(
            response,
            _('You are not allowed to edit this entity: {}').format(invoice),
            status_code=403,
            html=True,
        )

    @skipIfCustomServiceLine
    def test_discount__amount_per_line(self):
        "Other type of discount: amount per line."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )

        discount_unit = ServiceLine.Discount.LINE_AMOUNT
        response = self.client.post(
            self._build_msave_url(invoice),
            data={
                service_line.entity_type_id: json_dump({
                    'service_line_formset-TOTAL_FORMS':       1,
                    'service_line_formset-INITIAL_FORMS':     1,
                    'service_line_formset-MAX_NUM_FORMS':     '',
                    'service_line_formset-0-cremeentity_ptr': service_line.id,
                    'service_line_formset-0-user':            user.id,
                    'service_line_formset-0-on_the_fly_item': 'on the fly service updated',
                    'service_line_formset-0-unit_price':      '100.0',
                    'service_line_formset-0-quantity':        '2',
                    'service_line_formset-0-discount':        '20',
                    'service_line_formset-0-discount_unit':   discount_unit,
                    'service_line_formset-0-vat_value':       Vat.objects.all()[1].id,
                    'service_line_formset-0-unit':            'day',
                }),
            },
        )
        self.assertNoFormError(response)
        self.assertEqual(1, ServiceLine.objects.count())

        service_line = self.refresh(service_line)
        self.assertEqual(discount_unit, service_line.discount_unit)

    @skipIfCustomServiceLine
    def test_discount__amount_per_item(self):
        "Other type of discount: amount per item."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        service_line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='on the fly service', unit_price=Decimal('50.0'),
        )

        discount_unit = ServiceLine.Discount.ITEM_AMOUNT
        response = self.client.post(
            self._build_msave_url(invoice),
            data={
                service_line.entity_type_id: json_dump({
                    'service_line_formset-TOTAL_FORMS':       1,
                    'service_line_formset-INITIAL_FORMS':     1,
                    'service_line_formset-MAX_NUM_FORMS':     '',
                    'service_line_formset-0-cremeentity_ptr': service_line.id,
                    'service_line_formset-0-user':            user.id,
                    'service_line_formset-0-on_the_fly_item': 'on the fly service updated',
                    'service_line_formset-0-unit_price':      '100.0',
                    'service_line_formset-0-quantity':        '2',
                    'service_line_formset-0-discount':        '20',
                    'service_line_formset-0-discount_unit':   discount_unit,
                    'service_line_formset-0-vat_value':       Vat.objects.all()[1].id,
                    'service_line_formset-0-unit':            'day',
                }),
            },
        )
        self.assertNoFormError(response)
        self.assertEqual(1, ServiceLine.objects.count())

        self.assertEqual(discount_unit, self.refresh(service_line).discount_unit)

    @skipIfCustomServiceLine
    def test_related_service(self):
        "1 service line updated with concrete related Service."
        user = self.login_as_root_and_get()

        sub_cat = SubCategory.objects.all()[0]
        shipping = Service.objects.create(
            user=user, name='Shipping',
            category=sub_cat.category,
            sub_category=sub_cat,
            unit_price=Decimal('60.0'),
        )

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        line = ServiceLine.objects.create(
            user=user, related_document=invoice,
            related_item=shipping,
            unit_price=Decimal('50.0'),
            vat_value=Vat.objects.all()[0],
        )

        response = self.client.post(
            self._build_msave_url(invoice),
            data={
                line.entity_type_id: json_dump({
                    'service_line_formset-TOTAL_FORMS':       1,
                    'service_line_formset-INITIAL_FORMS':     1,
                    'service_line_formset-MAX_NUM_FORMS':     '',
                    'service_line_formset-0-cremeentity_ptr': line.id,
                    'service_line_formset-0-user':            user.id,
                    # 'service_line_formset-0-on_the_fly_item': '',  # <==
                    'service_line_formset-0-unit_price':      '51',
                    'service_line_formset-0-quantity':        str(line.quantity),
                    'service_line_formset-0-discount':        str(line.discount),
                    'service_line_formset-0-discount_unit':   str(line.discount_unit),
                    'service_line_formset-0-vat_value':       line.vat_value_id,
                    'service_line_formset-0-unit':            line.unit,
                }),
            },
        )
        self.assertNoFormError(response)

        line = self.refresh(line)
        self.assertIsNone(line.on_the_fly_item)
        self.assertEqual(Decimal('51'), line.unit_price)

    def test_errors(self):
        "Bad related model."
        user = self.login_as_root_and_get()
        orga = FakeOrganisation.objects.create(user=user, name='Foxhound')
        ct_id = ContentType.objects.get_for_model(ProductLine).id
        self.assertPOST404(
            self._build_msave_url(orga),
            data={
                ct_id: json_dump({
                    'product_line_formset-TOTAL_FORMS':       1,
                    'product_line_formset-INITIAL_FORMS':     0,
                    'product_line_formset-MAX_NUM_FORMS':     '',
                    'product_line_formset-0-user':            user.id,
                    'product_line_formset-0-on_the_fly_item': 'New on the fly product',
                    'product_line_formset-0-unit_price':      '69.0',
                    'product_line_formset-0-quantity':        '2',
                    'product_line_formset-0-discount':        '50.00',
                    'product_line_formset-0-discount_unit':   '1',
                    'product_line_formset-0-vat_value':       Vat.objects.first().id,
                    'product_line_formset-0-unit':            'month',
                }),
            },
        )

    @skipIfCustomProductLine
    def test_validation_errors__no_saved_line(self):
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        name = 'new on the fly product'
        quantity = '2'
        unit = 'month'
        ct_id = ContentType.objects.get_for_model(ProductLine).id
        response = self.assertPOST409(
            self._build_msave_url(invoice),
            data={
                ct_id: json_dump({
                    'product_line_formset-TOTAL_FORMS':   1,
                    'product_line_formset-INITIAL_FORMS': 0,
                    'product_line_formset-MAX_NUM_FORMS':     '',
                    'product_line_formset-0-user':            user.id,
                    'product_line_formset-0-on_the_fly_item': name,
                    # 'product_line_formset-0-unit_price':    ...,   Missing
                    'product_line_formset-0-quantity':        quantity,
                    'product_line_formset-0-discount':        '50.00',
                    'product_line_formset-0-discount_unit':   '1',
                    'product_line_formset-0-vat_value':       Vat.objects.all()[0].id,
                    'product_line_formset-0-unit':            unit,
                }),
            },
        )
        self.assertTemplateUsed(response, 'billing/frags/lines-errors.html')

        errors = response.context.get('errors')
        self.assertIsList(errors, length=1)

        error = errors[0]
        self.assertIsDict(error, length=3)
        self.assertIsNone(error.get('item', -1))
        self.assertIn('instance', error)
        self.assertListEqual(
            [(ProductLine._meta.get_field('unit_price'), [_('This field is required.')])],
            error.get('errors'),
        )

    @skipIfCustomProductLine
    def test_validation_errors__edited_line(self):
        "Edited line + non field error."
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        line = ProductLine.objects.create(
            user=user, related_document=invoice,
            on_the_fly_item='Awesome product',
            unit_price=Decimal('50.0'),
            vat_value=Vat.objects.all()[0],
        )
        response = self.assertPOST409(
            self._build_msave_url(invoice),
            data={
                line.entity_type_id: json_dump({
                    'product_line_formset-TOTAL_FORMS':       1,
                    'product_line_formset-INITIAL_FORMS':     1,
                    'product_line_formset-MAX_NUM_FORMS':     '',
                    'product_line_formset-0-cremeentity_ptr': line.id,
                    'product_line_formset-0-user':            user.id,
                    'product_line_formset-0-on_the_fly_item': 'New name',
                    'product_line_formset-0-unit_price':      str(line.unit_price),
                    'product_line_formset-0-quantity':        str(line.quantity),
                    'product_line_formset-0-vat_value':       line.vat_value_id,
                    'product_line_formset-0-unit':            line.unit,

                    # Error:
                    'product_line_formset-0-discount_unit': str(ProductLine.Discount.PERCENT),
                    'product_line_formset-0-discount':      '101.00',
                }),
            },
        )
        self.assertTemplateUsed(response, 'billing/frags/lines-errors.html')

        errors = response.context.get('errors')
        self.assertIsList(errors, length=1)

        error = errors[0]
        self.assertIsDict(error, length=3)
        self.assertEqual(line.on_the_fly_item, error.get('item'))  # Not 'New name'
        self.assertIn('instance', error)
        self.assertListEqual(
            [(
                None,
                [_(
                    'If you choose % for your discount unit, '
                    'your discount must be between 1 and 100%'
                )],
            )],
            error.get('errors'),
        )

    @skipIfCustomProductLine
    def test_order(self):
        user = self.login_as_root_and_get()

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001')[0]
        lines = [
            ProductLine.objects.create(
                user=user, related_document=invoice,
                unit_price=Decimal('50.0'), on_the_fly_item=f'Product {order}',
                order=order,
            ) for order in range(1, 4)
        ]

        data = {
            'product_line_formset-TOTAL_FORMS': len(lines) + 1,
            'product_line_formset-INITIAL_FORMS': len(lines),
            'product_line_formset-MAX_NUM_FORMS': '',
        }

        for index, line in enumerate(lines):
            data.update({
                f'product_line_formset-{index}-cremeentity_ptr': line.id,
                f'product_line_formset-{index}-user':            user.id,
                f'product_line_formset-{index}-on_the_fly_item': line.on_the_fly_item,
                f'product_line_formset-{index}-unit_price':      str(line.unit_price),
                f'product_line_formset-{index}-quantity':        str(line.quantity),
                f'product_line_formset-{index}-discount':        str(line.discount),
                f'product_line_formset-{index}-discount_unit':   str(line.discount_unit),
                f'product_line_formset-{index}-vat_value':       line.vat_value_id,
                f'product_line_formset-{index}-unit':            line.unit,
            })

        data.update({
            'product_line_formset-3-user':            user.id,
            'product_line_formset-3-on_the_fly_item': 'New on the fly product',
            'product_line_formset-3-unit_price':      '69.0',
            'product_line_formset-3-quantity':        '2',
            'product_line_formset-3-discount':        '50.00',
            'product_line_formset-3-discount_unit':   '1',
            'product_line_formset-3-vat_value':       Vat.objects.first().id,
            'product_line_formset-3-unit':            'month',
        })

        response = self.client.post(
            self._build_msave_url(invoice),
            data={lines[0].entity_type_id: json_dump(data)},
        )

        self.assertNoFormError(response)

        self.assertEqual([
            (1, 'Product 1'),
            (2, 'Product 2'),
            (3, 'Product 3'),
            (4, 'New on the fly product'),
        ], [
            (line.order, line.on_the_fly_item)
            for line in ProductLine.objects.order_by('order')
        ])


@skipIfCustomOrganisation
@skipIfCustomInvoice
class LinesReorderingTestCase(_BillingTestCase):
    @staticmethod
    def _build_url(invoice, line):
        return reverse(
            'billing__reorder_line',
            args=(invoice.id, line.entity_type_id, line.id),
        )

    @parameterized.expand([
        ('Product 1', 3, [
            (1, 'Product 2'),
            (2, 'Product 3'),
            (3, 'Product 1'),
            (0, 'Service 1'),
            (0, 'Service 2'),
        ]),
        ('Product 3', 1, [
            (1, 'Product 3'),
            (2, 'Product 1'),
            (3, 'Product 2'),
            (0, 'Service 1'),
            (0, 'Service 2'),
        ]),
        ('Product 1', 2, [
            (1, 'Product 2'),
            (2, 'Product 1'),
            (3, 'Product 3'),
            (0, 'Service 1'),
            (0, 'Service 2'),
        ]),
        ('Service 1', 3, [
            (0, 'Product 1'),
            (0, 'Product 2'),
            (0, 'Product 3'),
            (1, 'Service 2'),
            (2, 'Service 1'),
        ]),
    ])
    @skipIfCustomProductLine
    def test_ok(self, target_name, next_order, expected):
        user = self.login_as_root_and_get()
        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001', discount=0)[0]
        default_vat = Vat.objects.default()
        create_prod_line = partial(
            ProductLine.objects.create,
            user=user, related_document=invoice, vat_value=default_vat, unit_price=Decimal('10'),
        )
        create_serv_line = partial(
            ServiceLine.objects.create,
            user=user, related_document=invoice, vat_value=default_vat, unit_price=Decimal('10'),
        )

        lines = {
            **{
                f'Product {order}': create_prod_line(on_the_fly_item=f'Product {order}')
                for order in range(1, 4)
            },
            **{
                f'Service {order}': create_serv_line(on_the_fly_item=f'Service {order}')
                for order in range(1, 3)
            }
        }
        url = self._build_url(invoice, lines[target_name])

        with patch('creme.billing.models.Invoice.save') as fake_invoice_save:
            self.assertPOST200(url, data={'target': next_order})

        # invoice.refresh_from_db()
        invoice = self.refresh(invoice)
        self.assertEqual(
            expected,
            [
                (line.order, line.on_the_fly_item)
                for model in (ProductLine, ServiceLine)
                for line in invoice.get_lines(model)  # .order_by('order')
            ],
        )

        # billing document save() is never called !
        self.assertEqual(0, fake_invoice_save.call_count)

    def test_invalid_ids(self):
        user = self.login_as_root_and_get()
        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001', discount=0)[0]

        line = ProductLine.objects.create(
            user=user, related_document=invoice, vat_value=Vat.objects.default(),
            unit_price=Decimal('10'), on_the_fly_item='Product A'
        )
        data = {'target': 1}

        self.assertPOST404(
            self._build_url(invoice=line, line=line), data=data,
        )
        self.assertPOST404(
            self._build_url(invoice=invoice, line=invoice), data=data,
        )
        self.assertPOST404(
            # reverse('billing__reorder_line', args=(self.UNUSED_PK, line.pk)),
            reverse('billing__reorder_line', args=(self.UNUSED_PK, line.entity_type_id, line.pk)),
            data=data,
        )
        self.assertPOST404(
            # reverse('billing__reorder_line', args=(invoice.pk, self.UNUSED_PK)),
            reverse(
                'billing__reorder_line',
                args=(invoice.id, line.entity_type_id, self.UNUSED_PK),
            ),
            data=data,
        )

    def test_forbidden__app_perms(self):
        user = self.login_as_standard(
            # allowed_apps=['persons', 'billing'],
            allowed_apps=['persons'],
        )
        self.add_credentials(user.role, own='*')

        create_orga = partial(Organisation.objects.create, user=user)
        source = create_orga(name='Source Orga')
        target = create_orga(name='Target Orga')

        invoice = Invoice.objects.create(
            user=user, name='Inv0001', source=source, target=target,
        )

        line = ProductLine.objects.create(
            user=user, related_document=invoice, vat_value=Vat.objects.default(),
            unit_price=Decimal('10'), on_the_fly_item='Product A',
        )
        response = self.client.post(
            self._build_url(invoice=invoice, line=line), data={'target': 1},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        self.assertContains(
            response,
            text=_('You are not allowed to access to the app: {}').format(_('Billing')),
            status_code=403,
        )

    def test_forbidden__edition_perms(self):
        user = self.login_as_standard(
            allowed_apps=['persons', 'billing'],
            creatable_models=[Invoice, Organisation],
        )
        self.add_credentials(user.role, own='!CHANGE')

        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001', discount=0)[0]
        self.assertFalse(user.has_perm_to_change(invoice))

        line = ProductLine.objects.create(
            user=user, related_document=invoice, vat_value=Vat.objects.default(),
            unit_price=Decimal('10'), on_the_fly_item='Product A',
        )
        response = self.client.post(
            self._build_url(invoice=invoice, line=line), data={'target': 1},
            headers={'X-Requested-With': 'XMLHttpRequest'},
        )
        self.assertContains(
            response,
            text=_('You are not allowed to edit this entity: {}').format(invoice),
            status_code=403,
        )

    def test_invalid_target(self):
        user = self.login_as_root_and_get()
        invoice = self.create_invoice_n_orgas(user=user, name='Invoice001', discount=0)[0]
        line = ProductLine.objects.create(
            user=user, related_document=invoice, vat_value=Vat.objects.default(),
            unit_price=Decimal('10'), on_the_fly_item='Product A'
        )
        url = self._build_url(invoice=invoice, line=line)
        self.assertPOST404(url, data={})
        self.assertPOST409(url, data={'target': 0})
