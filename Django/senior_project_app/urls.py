from django.urls import path
from django.contrib.auth.views import LogoutView
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('', views.home, name="home"),
    path('login/', views.SiteLoginView.as_view(), name="login"),
    path('logout/', LogoutView.as_view(), name="logout"),
    path('register/', views.register, name="register"),
    path('plans/', views.plans_view, name="plans"),
    path('aboutus/', views.about_us, name="aboutus"),
    path('contacts/', views.contacts, name="contacts"),
    path('dashboard/', views.dashboard, name="dashboard"),
    path('profile/', views.profile, name="profile"),
    # >> EXTRA URLS TO RESET THE STUPID PASSWORD
    path("password-reset/", auth_views.PasswordResetView.as_view(template_name="registration/password_reset_form.html", email_template_name="registration/password_reset_email.html", subject_template_name="registration/password_reset_subject.txt", success_url="/password-reset/done/"), name="password_reset"),
    path("password-reset/done/", auth_views.PasswordResetDoneView.as_view(template_name="registration/password_reset_done.html"), name="password_reset_done"),
    path("reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(template_name="registration/password_reset_confirm.html", success_url="/reset/done/"), name="password_reset_confirm"),
    path("reset/done/", auth_views.PasswordResetCompleteView.as_view(template_name="registration/password_reset_complete.html"), name="password_reset_complete"),
    # ////// END OF PROFILE URLS //////
    path('devices-reports/', views.device_reports, name="reports"),
    path('devices-heartbeats/', views.device_heartbeats, name="heartbeats"),
    path('devices-performances/', views.device_performances, name="performances"),
    path('devices-processes/', views.device_processes, name="processes"),
    path('devices-services/', views.device_services, name="services"),
    path('offices/', views.location, name="offices"),
    path('reviews/', views.reviews, name="reviews"),
    path('device-details-<str:hostname>/', views.device_details, name="device_details"),
    path('device-ind/', views.individual_device, name="individual_device"),
    path('add-device/', views.add_device, name="add_device"),
    path('devices/<int:pk>/remove/', views.remove_device, name="remove_device"),
    path('api/agent/status/', views.agent_status, name="agent_status"),
    path('api/agent/computers/', views.agent_computers, name="agent_computers"),
    # >> New ones
    path('api/agent/enroll/', views.agent_enroll, name="agent_enroll"),
    path('api/agent/report/', views.agent_report, name="agent_report"),

# ///////////////////Franks Testing URL's////////////////////////////////////
    path('agent/', views.view_report, name="view_report"),
    path('api/agent/heartbeat/', views.agent_heartbeat, name="agent_heartbeat"),
    path('api/agent/performance/', views.agent_performance, name="agent_performance"),
    path('api/agent/processes/', views.agent_processes, name="agent_processes"),
    path('api/agent/services/', views.agent_services, name="agent_services"),
    path('api/agent/files/', views.agent_files, name="agent_files"),
    path('api/agent/commands/', views.agent_commands, name="agent_commands"),
    path('api/agent/commands/result/', views.agent_command_result, name="agent_command_result"),
    path('api/agent/commands/status/', views.agent_command_status, name="agent_command_status"),
    path('debug/queue-command/', views.debug_queue_command, name="debug_queue_command"),
# ///////////////////Franks Testing URL's////////////////////////////////////
]