from django.contrib import admin, messages

from user.models import User
from user.services import activate_account, deactivate_account


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_staff", "is_superuser", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email",)
    ordering = ("email",)
    exclude = ("password",)
    readonly_fields = ("public_id", "last_login", "created_at", "updated_at")
    actions = ["activate_accounts", "deactivate_accounts"]

    def has_add_permission(self, request):
        # Accounts are created through createsuperuser, the manager, or invite
        # flows (Task 2.05 and later), never through the admin add form.
        return False

    @admin.action(description="Activate selected accounts")
    def activate_accounts(self, request, queryset):
        for user in queryset:
            activate_account(user)
        self.message_user(request, f"{queryset.count()} account(s) activated.")

    @admin.action(description="Deactivate selected accounts (ends their sessions)")
    def deactivate_accounts(self, request, queryset):
        # Q5: an admin cannot deactivate the account they are signed in with.
        own_account_selected = queryset.filter(pk=request.user.pk).exists()
        deactivated = 0
        for user in queryset.exclude(pk=request.user.pk):
            deactivate_account(user)
            deactivated += 1
        if own_account_selected:
            self.message_user(
                request,
                "Your own account was not deactivated.",
                level=messages.WARNING,
            )
        self.message_user(request, f"{deactivated} account(s) deactivated.")
