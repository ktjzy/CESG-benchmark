"""Tests use synthetic images and intercept every requests.post call."""
import base64
from io import BytesIO
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from PIL import Image
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'src'))
import gpt_assist as api


SECRET = 'unit-test-secret-do-not-log'
EMPTY = {name: '无' for name in api.GROUPS}
ITEMS = dict(EMPTY, objects='平台外侧缺少防护栏')
TEXT = '平台外侧没有防护栏。'


def reply(payload, request_id='req_first', end='stop', refusal=None, status=200):
    result = Mock(status_code=status, headers={'x-request-id': request_id})
    result.json.return_value = {
        'model': 'gpt-4o-2024-08-06', 'choices': [{
            'finish_reason': end,
            'message': {'content': json.dumps(payload), 'refusal': refusal},
        }],
    }
    return result


class ClientTests(unittest.TestCase):
    def setUp(self):
        mock = patch.object(api.requests, 'post')
        self.post = mock.start()
        self.addCleanup(mock.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / 'private-local-name.jpg'
        photo = Image.new('RGB', (2400, 1200), 'red')
        data = photo.getexif()
        data[270], data[274] = 'sensitive metadata', 6
        photo.save(self.path, exif=data)

    def test_success_and_privacy(self):
        self.post.side_effect = [reply(ITEMS), reply({'caption': TEXT}, 'req_second')]
        suggestion = api.suggest(self.path, SECRET)
        self.assertEqual(suggestion['caption'], TEXT)
        self.assertEqual(suggestion['missing_information'], ITEMS)
        self.assertEqual(suggestion['model'], 'gpt-4o-2024-08-06')
        self.assertEqual(suggestion['prompt_version'], api.PROMPT_VERSION)
        self.assertEqual(suggestion['request_ids'], ['req_first', 'req_second'])
        self.assertNotIn(SECRET, str(suggestion))
        self.assertEqual(self.post.call_count, 2)
        for call in self.post.call_args_list:
            self.assertEqual(call.args, ('https://api.openai.com/v1/chat/completions',))
            self.assertFalse(call.kwargs['allow_redirects'])
            self.assertTrue(call.kwargs['timeout'])
            self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer ' + SECRET)
            payload = call.kwargs['json']
            self.assertNotIn(SECRET, str(payload))
            self.assertNotIn(self.path.name, str(payload))
            self.assertFalse(payload['store'])
            schema = payload['response_format']['json_schema']
            self.assertTrue(schema['strict'])
            self.assertFalse(schema['schema']['additionalProperties'])
        first, second = [call.kwargs['json']['messages'][1]['content']
                         for call in self.post.call_args_list]
        self.assertEqual(len(first), 1)
        url = first[0]['image_url']['url']
        self.assertTrue(url.startswith('data:image/jpeg;base64,'))
        with Image.open(BytesIO(base64.b64decode(url.split(',')[1]))) as encoded:
            self.assertEqual(encoded.size, (1024, 2048))
            self.assertFalse(encoded.getexif())
        self.assertEqual(json.loads(second), ITEMS)

    def test_empty_checklist(self):
        self.post.side_effect = [reply(EMPTY), reply({'caption': ''})]
        self.assertEqual(api.suggest(self.path, SECRET)['caption'], '')

    def test_missing_key_model_or_image_is_local(self):
        for key in ('', '   ', 'abc\ndef', None):
            with self.assertRaises(api.AssistError):
                api.suggest(self.path, key)
        with self.assertRaises(api.AssistError):
            api.suggest(self.path, SECRET, 'wrong')
        with self.assertRaises(api.AssistError):
            api.suggest(self.path.with_suffix('.absent'), SECRET)
        self.post.assert_not_called()

    def test_errors_do_not_echo_keys_or_start_second_stage(self):
        for case in [
            reply({'objects': '无'}), reply(dict(ITEMS, attributes=[])),
            reply(dict(ITEMS, relationships='')), reply(ITEMS, refusal=SECRET),
            reply(ITEMS, end='length'), reply(ITEMS, status=307), reply(ITEMS, status=401),
            reply(ITEMS, status=429), requests.Timeout(SECRET), requests.ConnectionError(SECRET),
        ]:
            self.post.reset_mock()
            self.post.side_effect = [case]
            with self.assertRaises(api.AssistError) as err:
                api.suggest(self.path, SECRET)
            self.assertNotIn(SECRET, str(err.exception))
            self.assertEqual(self.post.call_count, 1)

    def test_bad_caption_is_never_silently_accepted(self):
        for facts, caption in [(ITEMS, ''), (EMPTY, TEXT), (ITEMS, ['invalid'])]:
            self.post.side_effect = [reply(facts), reply({'caption': caption})]
            with self.assertRaises(api.AssistError):
                api.suggest(self.path, SECRET)


if __name__ == '__main__':
    unittest.main()
