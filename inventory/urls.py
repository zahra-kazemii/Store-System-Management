from django.urls import path

from . import views

app_name = 'inventory'

urlpatterns = [
    path('stock/', views.stock_list, name='stock_list'),
    path('low-stock/', views.low_stock, name='low_stock'),
    path('kardex/<int:product_id>/', views.kardex, name='kardex'),
    path('movement/add/', views.movement_add, name='movement_add'),
    path('stocktake/', views.stocktake_list, name='stocktake_list'),
    path('stocktake/add/', views.stocktake_create, name='stocktake_create'),
    path('stocktake/<int:pk>/', views.stocktake_detail, name='stocktake_detail'),
    path('stocktake/<int:pk>/count/', views.stocktake_count, name='stocktake_count'),
    path('stocktake/<int:pk>/approve/', views.stocktake_approve, name='stocktake_approve'),
    path('stocktake/<int:pk>/reject/', views.stocktake_reject, name='stocktake_reject'),
]
