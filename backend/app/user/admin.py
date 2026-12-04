from django.contrib import admin

from user.models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "is_active", "is_staff", "is_superuser", "created_at")
    list_filter = ("is_active", "is_staff", "is_superuser")
    search_fields = ("email",)
    ordering = ("email",)
    exclude = ("password",)
    readonly_fields = ("public_id", "last_login", "created_at", "updated_at")

    def has_add_permission(self, request):
        # Accounts are created through createsuperuser, the manager, or invite
        # flows (Task 2.05 and later), never through the admin add form.
        return False
