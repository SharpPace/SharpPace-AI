"""Shared pagination conventions (Task 1.02).

Project default for every list endpoint. Views inherit it through
``REST_FRAMEWORK["DEFAULT_PAGINATION_CLASS"]``. Override only with a reason.
"""

from rest_framework.pagination import PageNumberPagination

from core.constants import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE


class StandardPagination(PageNumberPagination):
    page_size = DEFAULT_PAGE_SIZE
    page_size_query_param = "page_size"
    max_page_size = MAX_PAGE_SIZE
