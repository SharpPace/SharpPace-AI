import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.contrib.auth.models import PermissionsMixin
from django.contrib.auth.password_validation import validate_password
from django.db import models
from django.db.models import UniqueConstraint
from django.db.models.functions import Lower


def normalize_email(email):
    """Strip surrounding whitespace and lowercase the whole address.

    Applied on every write path (manager and model save), so no caller can
    store a value that the login lookup would fail to find.
    """
    if not email:
        return ""
    return email.strip().lower()


class UserManager(BaseUserManager):
    use_in_migrations = True

    @staticmethod
    def normalize_email(email):
        return normalize_email(email)

    def get_by_natural_key(self, username):
        return self.get(**{self.model.USERNAME_FIELD: self.normalize_email(username)})

    def _create(self, email, password, **extra_fields):
        normalized = self.normalize_email(email)
        if not normalized:
            raise ValueError("An email address is required.")
        user = self.model(email=normalized, **extra_fields)
        if password is None:
            user.set_unusable_password()
        else:
            validate_password(password, user=user)
            user.set_password(password)
        user.save(using=self._db)
        return user

    def create_user(self, email, password=None, **extra_fields):
        # Privilege flags are forced, never taken from the caller.
        extra_fields["is_staff"] = False
        extra_fields["is_superuser"] = False
        return self._create(email, password, **extra_fields)

    def create_superuser(self, email, password=None, **extra_fields):
        if extra_fields.get("is_staff") is False:
            raise ValueError("Superuser must have is_staff=True.")
        if extra_fields.get("is_superuser") is False:
            raise ValueError("Superuser must have is_superuser=True.")
        extra_fields["is_staff"] = True
        extra_fields["is_superuser"] = True
        return self._create(email, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    public_id = models.UUIDField(unique=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    # Email verification (Task 2.06, decision V2). False until the link is used.
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = "email"
    REQUIRED_FIELDS = []

    class Meta:
        constraints = [
            UniqueConstraint(Lower("email"), name="user_email_ci_unique"),
        ]

    def save(self, *args, **kwargs):
        self.email = normalize_email(self.email)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.email
