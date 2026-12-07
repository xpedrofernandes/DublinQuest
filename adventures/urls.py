# Expose guest-session setup; quest resource routes are registered by the project router.
from django.urls import path
from .views import guest_session, guest_rewards

urlpatterns = [
    path("session/", guest_session, name="guest-session"),
    path("rewards/", guest_rewards, name="guest-rewards"),
]
