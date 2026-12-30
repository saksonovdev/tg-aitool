"""Offline release contract: exact SHA and numeric ordering, never prereleases."""

import unittest

import updater


SHA = '0123456789abcdef' * 2 + '89abcdef'
TAG = 'v0.1.0'
INVALID_VERSIONS = (
    '', '0.1', '0.1.0.1', '0.x.0', '0.-1.0', '0.1.0-rc.1',
    '0.1.0+build', ' 0.1.0', '0.1.0 ', '0.1.0\n',
)


def manifest(**changes):
    return {'schema': 1, 'version': '0.1.0', 'telegram_mcp': SHA, **changes}


class ValidateTests(unittest.TestCase):
    def test_returns_exact_full_sha(self):
        for sha in (SHA, 'a' * 40):
            with self.subTest(sha=sha):
                self.assertEqual(updater.validate(manifest(telegram_mcp=sha), TAG), sha)

    def test_requires_object_and_all_fields(self):
        for value in (None, [], '0.1.0'):
            with self.subTest(value=value):
                self.assertRaises(ValueError, updater.validate, value, TAG)
        for field in manifest():
            data = manifest()
            del data[field]
            with self.subTest(missing=field):
                self.assertRaises(ValueError, updater.validate, data, TAG)

    def test_schema_requires_integer_one(self):
        for schema in (True, False, 1.0, '1', 0, 2, None):
            with self.subTest(schema=schema):
                self.assertRaises(ValueError, updater.validate, manifest(schema=schema), TAG)

    def test_requires_40_lowercase_hex_characters(self):
        for sha in (SHA[:-1], SHA + 'a', SHA.upper(), SHA[:-1] + 'g',
                    SHA + '\n', ' ' + SHA, '', None, 123):
            with self.subTest(sha=sha):
                data = manifest(telegram_mcp=sha)
                self.assertRaises(ValueError, updater.validate, data, TAG)

    def test_requires_exact_tag_and_version(self):
        for tag in ('v0.1.1', '0.1.0', 'V0.1.0', TAG + '\n', TAG + '-rc.1', None):
            with self.subTest(tag=tag):
                self.assertRaises(ValueError, updater.validate, manifest(), tag)
        for version in ('0.1.1', TAG, '0.1.0 ', None, 1):
            with self.subTest(version=version):
                self.assertRaises(ValueError, updater.validate, manifest(version=version), TAG)

    def test_matching_malformed_versions_still_fail(self):
        for version in INVALID_VERSIONS:
            with self.subTest(version=version):
                data = manifest(version=version)
                self.assertRaises(ValueError, updater.validate, data, 'v' + version)


class NewerTests(unittest.TestCase):
    def test_numeric_order_and_equality(self):
        for tag, current, expected in (
            (TAG, '0.1.0', False),
            (TAG, '0.0.0', True),
            ('v0.1.10', '0.1.9', True),
            ('v0.1.9', '0.1.10', False),
            ('v0.10.0', '0.9.99', True),
            ('v10.0.0', '9.99.99', True),
            ('v1.99.99', '2.0.0', False),
        ):
            with self.subTest(tag=tag, current=current):
                self.assertIs(updater.newer(tag, current), expected)

    def test_rejects_malformed_tag(self):
        for tag in ('0.1.0', 'V0.1.0', 'vv0.1.0', ' ' + TAG, None, 1):
            with self.subTest(tag=tag):
                self.assertRaises(ValueError, updater.newer, tag, '0.1.0')
        for version in INVALID_VERSIONS:
            with self.subTest(version=version):
                self.assertRaises(ValueError, updater.newer, 'v' + version, '0.1.0')

    def test_rejects_malformed_current(self):
        for current in (TAG, None, 1, *INVALID_VERSIONS):
            with self.subTest(current=current):
                self.assertRaises(ValueError, updater.newer, TAG, current)


if __name__ == '__main__':
    unittest.main()
