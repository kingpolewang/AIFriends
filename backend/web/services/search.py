"""Shared bounded search, relevance ordering and page parsing."""
import re
import unicodedata

from django.db.models import Case, IntegerField, Q, Value, When


def search_query(value):
    query = re.sub(r'\s+', ' ', unicodedata.normalize('NFKC', str(value or ''))).strip()
    if len(query) > 80:
        raise ValueError('搜索内容不能超过 80 个字符')
    if len(query.split()) > 8:
        raise ValueError('最多输入 8 个关键词，用空格分隔')
    return query


def pagination(params, default=20, maximum=60):
    try:
        return max(0, int(params.get('items_count', 0))), min(maximum, max(1, int(params.get('page_size', default))))
    except (ValueError, TypeError):
        raise ValueError('分页参数无效') from None


def search_rows(rows, query, fields, *, primary, extra=None):
    """Every word must match; titles/names rank above descriptions and lyrics.

    `extra` returns a Q using a subquery, keeping tag matches from multiplying
    result rows or making pagination skip/duplicate records.
    """
    if not query:
        return rows
    rank = Case(When(**{f'{primary}__iexact': query}, then=Value(100)), default=Value(0), output_field=IntegerField())
    for term in query.split():
        match = Q()
        for field, weight in fields.items():
            condition = Q(**{f'{field}__icontains': term})
            match |= condition
            rank += Case(When(condition, then=Value(weight)), default=Value(0), output_field=IntegerField())
        if extra:
            condition = extra(term)
            match |= condition
            rank += Case(When(condition, then=Value(8)), default=Value(0), output_field=IntegerField())
        rows = rows.filter(match)
    return rows.annotate(search_rank=rank)
