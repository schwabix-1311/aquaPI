#!/usr/bin/env python3
""" Every Setting label of the node types is an i18n key, see Setting.label -
    without a translation the SPA shows 'pages.settings.fields.<label>'.
"""

import re
from pathlib import Path

import pytest

from aquaPi import db
from aquaPi.driver import create_io_registry

LOCALES = Path(__file__).parent.parent / 'aquaPi/static/spa/i18n/locales'


def _labels(fields):
    for field in fields:
        yield field['label']
        yield from _labels(field['attrs'].get('recordSchema') or [])


@pytest.mark.parametrize('lang', ['de', 'en'])
def test_all_setting_labels_are_translated(lang):
    create_io_registry()
    labels = {label for schema in db.get_node_type_schema().values()
              for label in _labels(schema['fields'])}
    assert {'step', 'outputPort', 'alertCondLimit'} <= labels

    text = (LOCALES / f'{lang}.js').read_text(encoding='utf8')
    block = re.search(r'^\t\t\tfields: \{\n(.*?)^\t\t\t\}', text, re.M | re.S)
    translated = set(re.findall(r'^\t{4}(\w+):', block[1], re.M))
    assert not labels - translated
