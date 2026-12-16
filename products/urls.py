from django.urls import path

from . import views

app_name = 'products'

urlpatterns = [
    path('groups/', views.group_list, name='group_list'),
    path('groups/add/', views.group_add, name='group_add'),
    path('groups/<int:pk>/edit/', views.group_edit, name='group_edit'),
    path('list/', views.product_list, name='product_list'),
    path('add/', views.product_add, name='product_add'),
    path('labels/', views.product_labels, name='product_labels'),
    path('<int:pk>/edit/', views.product_edit, name='product_edit'),
    path('<int:pk>/label/', views.product_label, name='product_label'),
    path('<int:pk>/toggle/', views.product_toggle, name='product_toggle'),
]
