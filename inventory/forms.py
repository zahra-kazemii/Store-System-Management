from django import forms

from products.models import Product, ProductGroup

from .models import StockMovement


class StockSearchForm(forms.Form):
    """GET form to search the stock list by name/barcode and filter by group."""

    q = forms.CharField(required=False, label='جست‌وجو (نام یا بارکد)')
    group = forms.ModelChoiceField(
        queryset=ProductGroup.objects.order_by('name'),
        required=False,
        empty_label='همه گروه‌ها',
        label='گروه',
    )


class KardexFilterForm(forms.Form):
    """Optional date-range filter for a product's kardex."""

    start = forms.DateField(
        required=False,
        label='از تاریخ',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )
    end = forms.DateField(
        required=False,
        label='تا تاریخ',
        widget=forms.DateInput(attrs={'type': 'date'}),
    )


class ManualMovementForm(forms.Form):
    """Form for a manual stock-in / stock-out entry.

    The quantity is entered as a positive amount; the view turns it into a
    signed value based on the selected movement type.
    """

    product = forms.ModelChoiceField(
        queryset=Product.objects.order_by('name'),
        label='کالا',
        error_messages={'required': 'انتخاب کالا الزامی است.'},
    )
    movement_type = forms.ChoiceField(
        choices=[
            (StockMovement.MovementType.MANUAL_IN, StockMovement.MovementType.MANUAL_IN.label),
            (StockMovement.MovementType.MANUAL_OUT, StockMovement.MovementType.MANUAL_OUT.label),
        ],
        label='نوع حرکت',
        error_messages={'required': 'انتخاب نوع حرکت الزامی است.'},
    )
    quantity = forms.IntegerField(
        min_value=1,
        label='مقدار',
        error_messages={
            'required': 'مقدار الزامی است.',
            'invalid': 'مقدار باید یک عدد صحیح باشد.',
            'min_value': 'مقدار باید بزرگ‌تر از صفر باشد.',
        },
    )
    reason = forms.CharField(
        required=False,
        label='دلیل',
        widget=forms.Textarea(attrs={'rows': 2}),
    )


class StockTakeCreateForm(forms.Form):
    """Optional note when starting a new stocktake."""

    note = forms.CharField(
        required=False,
        label='یادداشت',
        widget=forms.Textarea(attrs={'rows': 2}),
    )


class StockTakeSearchForm(forms.Form):
    """GET form to find a product line while counting (by name or barcode)."""

    q = forms.CharField(required=False, label='جست‌وجو (نام یا بارکد)')
