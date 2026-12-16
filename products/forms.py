from django import forms

from .models import Product, ProductGroup


class ProductGroupForm(forms.ModelForm):
    class Meta:
        model = ProductGroup
        fields = ['name', 'is_returnable']
        labels = {
            'name': 'نام گروه',
            'is_returnable': 'قابل برگشت',
        }
        # Persian error when the name is not unique
        error_messages = {
            'name': {'unique': 'گروهی با این نام از قبل وجود دارد.'},
        }


class ProductSearchForm(forms.Form):
    """Simple GET form used to search and filter the product list."""

    q = forms.CharField(required=False, label='جست‌وجو (نام یا بارکد)')
    group = forms.ModelChoiceField(
        queryset=ProductGroup.objects.order_by('name'),
        required=False,
        empty_label='همه گروه‌ها',
        label='گروه',
    )
    status = forms.ChoiceField(
        required=False,
        label='وضعیت',
        choices=[('', 'همه'), ('active', 'فعال'), ('inactive', 'غیرفعال')],
    )


class LabelSelectForm(forms.Form):
    """GET form used to pick products for label printing."""

    q = forms.CharField(required=False, label='جست‌وجو (نام یا بارکد)')
    group = forms.ModelChoiceField(
        queryset=ProductGroup.objects.order_by('name'),
        required=False,
        empty_label='همه گروه‌ها',
        label='گروه',
    )
    internal_only = forms.BooleanField(required=False, label='فقط بارکد داخلی')


class ProductForm(forms.ModelForm):
    """Add-product form (stock, is_active and is_internal_barcode are excluded)."""

    # Declared explicitly to add help text and a Persian "already exists" error.
    barcode = forms.CharField(
        required=False,
        max_length=50,
        label='بارکد',
        help_text='اگر خالی بماند، سیستم یک بارکد داخلی می‌سازد.',
        error_messages={'unique': 'کالایی با این بارکد از قبل وجود دارد.'},
    )

    class Meta:
        model = Product
        fields = ['name', 'barcode', 'group', 'unit', 'purchase_price', 'sale_price', 'min_stock']
        # Persian validation messages
        error_messages = {
            'name': {'required': 'نام کالا الزامی است.'},
            'group': {'required': 'انتخاب گروه الزامی است.'},
            'unit': {'required': 'انتخاب واحد الزامی است.'},
            'purchase_price': {
                'required': 'قیمت خرید الزامی است.',
                'invalid': 'قیمت خرید باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'قیمت خرید نمی‌تواند منفی باشد.',
            },
            'sale_price': {
                'required': 'قیمت فروش الزامی است.',
                'invalid': 'قیمت فروش باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'قیمت فروش نمی‌تواند منفی باشد.',
            },
            'min_stock': {
                'invalid': 'حداقل موجودی باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'حداقل موجودی نمی‌تواند منفی باشد.',
            },
        }

    def clean_barcode(self):
        # Strip spaces; a barcode with only spaces counts as empty.
        return (self.cleaned_data.get('barcode') or '').strip()


class ProductEditForm(forms.ModelForm):
    """Edit-product form. Prices can only be changed by a manager."""

    # barcode is required here (it must not become empty on edit).
    barcode = forms.CharField(
        max_length=50,
        label='بارکد',
        error_messages={'required': 'بارکد نمی‌تواند خالی باشد.'},
    )

    class Meta:
        model = Product
        # stock, is_active and is_internal_barcode are not editable here.
        fields = ['name', 'barcode', 'group', 'unit', 'min_stock', 'purchase_price', 'sale_price']
        # Persian validation messages
        error_messages = {
            'name': {'required': 'نام کالا الزامی است.'},
            'group': {'required': 'انتخاب گروه الزامی است.'},
            'unit': {'required': 'انتخاب واحد الزامی است.'},
            'purchase_price': {
                'required': 'قیمت خرید الزامی است.',
                'invalid': 'قیمت خرید باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'قیمت خرید نمی‌تواند منفی باشد.',
            },
            'sale_price': {
                'required': 'قیمت فروش الزامی است.',
                'invalid': 'قیمت فروش باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'قیمت فروش نمی‌تواند منفی باشد.',
            },
            'min_stock': {
                'invalid': 'حداقل موجودی باید یک عدد بزرگ‌تر یا مساوی صفر باشد.',
                'min_value': 'حداقل موجودی نمی‌تواند منفی باشد.',
            },
        }

    def __init__(self, *args, is_manager=True, **kwargs):
        super().__init__(*args, **kwargs)
        # A storekeeper may not change prices: disabling the fields makes
        # Django ignore any submitted value and keep the current price.
        if not is_manager:
            self.fields['purchase_price'].disabled = True
            self.fields['sale_price'].disabled = True

    def clean_barcode(self):
        # Strip spaces (a barcode with only spaces counts as empty).
        barcode = (self.cleaned_data.get('barcode') or '').strip()
        if not barcode:
            raise forms.ValidationError('بارکد نمی‌تواند خالی باشد.')
        # Must be unique, but the product itself is allowed to keep its barcode.
        exists = Product.objects.exclude(pk=self.instance.pk).filter(barcode=barcode).exists()
        if exists:
            raise forms.ValidationError('کالایی با این بارکد از قبل وجود دارد.')
        return barcode


