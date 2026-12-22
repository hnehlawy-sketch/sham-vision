from django.contrib.auth import views as auth
from django.urls import path
from stock import views

urlpatterns = [
    path('login/',auth.LoginView.as_view(template_name='stock/login.html',redirect_authenticated_user=True),name='login'),
    path('logout/',auth.LogoutView.as_view(),name='logout'),
    path('',views.directory,name='stock'),
    path('item/<int:item_id>/',views.item_view,name='item'),
    path('item/<int:item_id>/units/',views.unit_entry,name='unit_new'),
    path('item/<int:item_id>/units/<int:unit_id>/',views.unit_entry,name='unit_edit'),
    path('item/<int:item_id>/<str:operation>/',views.entry,name='entry'),
    path('new/',views.new_item,name='new_item'),
]
