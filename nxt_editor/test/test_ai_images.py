"""Pictures sent to the AI Assistant.

Attached with the Picture button, pasted or dropped into the message box,
a picture is kept beside the chats, shown in the message, and sent to the
provider in the form it takes: content blocks to Claude and Claude Code,
input images to OpenAI, image urls to xAI and local servers, and image
files to Codex.
"""
# Builtin
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

# External
from Qt import QtCore, QtGui

# Internal
from nxt_editor.ai import claude_code, codex, images
from nxt_editor.test import test_ai_assistant as base
from nxt_editor.test.test_ai_assistant import (AssistantPanelTests,
                                               FakeProcess, delta, wait_for)

setUpModule = base.setUpModule


def picture(width=20, height=10, color='#ff0000'):
    image = QtGui.QImage(width, height, QtGui.QImage.Format_RGB32)
    image.fill(QtGui.QColor(color))
    return image


class Kept(unittest.TestCase):

    def setUp(self):
        self.folder = tempfile.mkdtemp(prefix='nxt_ai_pictures_')
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        patch = mock.patch.object(images, 'IMAGES_DIR', self.folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_picture_is_kept_as_a_png_no_bigger_than_it_needs(self):
        path = images.keep(picture(4000, 1000))
        self.assertTrue(path.startswith(self.folder))
        kept = QtGui.QImage(path)
        self.assertEqual(images.LONGEST, kept.width())
        self.assertEqual(392, kept.height())
        self.assertIsNone(images.keep(os.path.join(self.folder, 'no.png')))

    def test_each_provider_gets_it_in_its_own_form(self):
        path = images.keep(picture())
        message = {'role': 'user', 'content': 'What is this?',
                   'images': [path]}
        data = images.encoded(path)
        self.assertEqual(
            [{'type': 'image', 'source': {'type': 'base64',
                                          'media_type': 'image/png',
                                          'data': data}},
             {'type': 'text', 'text': 'What is this?'}],
            images.anthropic(message)['content'])
        self.assertEqual(
            {'type': 'input_image',
             'image_url': 'data:image/png;base64,' + data},
            images.responses(message)['content'][1])
        self.assertEqual(
            {'type': 'image_url',
             'image_url': {'url': 'data:image/png;base64,' + data}},
            images.chat_completions(message)['content'][1])
        # Without pictures a message is as it was.
        plain = {'role': 'user', 'content': 'hi'}
        for form in (images.anthropic, images.responses,
                     images.chat_completions):
            self.assertEqual(plain, form(plain))

    def test_one_prompt_says_which_pictures_are_whose(self):
        first, second, third = [images.keep(picture()) for _ in range(3)]
        prompt = images.as_prompt([
            {'role': 'user', 'content': 'Look', 'images': [first]},
            {'role': 'assistant', 'content': 'A red box.'},
            {'role': 'user', 'content': 'And these?',
             'images': [second, third]}])
        self.assertIn('Look\n\n(Sent with picture 1 of those', prompt)
        self.assertIn('And these?\n\n(Sent with pictures 2 to 3', prompt)

    def test_claude_code_is_given_them_as_content_blocks(self):
        path = images.keep(picture())
        process = FakeProcess([delta('Red.'),
                               {'type': 'result', 'is_error': False}])
        with mock.patch.object(claude_code.subprocess, 'Popen',
                               return_value=process) as popen:
            text = ''.join(claude_code.stream_chat(
                [{'role': 'user', 'content': 'What?', 'images': [path]}],
                'the system', cli='claude'))
        self.assertEqual('Red.', text)
        args = popen.call_args[0][0]
        self.assertEqual('stream-json',
                         args[args.index('--input-format') + 1])
        sent = json.loads(process.stdin.getvalue().decode('utf-8'))
        content = sent['message']['content']
        self.assertEqual('image', content[0]['type'])
        self.assertTrue(content[-1]['text'].startswith('What?'))

    def test_codex_is_given_them_as_files(self):
        path = images.keep(picture())
        args = codex.exec_args('codex', 'system.md', pictures=[path])
        self.assertEqual(path, args[args.index('--image') + 1])
        self.assertEqual('-', args[-1])


class Panel(unittest.TestCase):
    setUp = AssistantPanelTests.setUp
    tearDown = AssistantPanelTests.tearDown

    def keep_here(self):
        folder = tempfile.mkdtemp(prefix='nxt_ai_pictures_')
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        patch = mock.patch.object(images, 'IMAGES_DIR', folder)
        patch.start()
        self.addCleanup(patch.stop)

    def test_a_pasted_picture_goes_with_the_message(self):
        self.keep_here()
        data = QtCore.QMimeData()
        data.setImageData(picture())
        self.assertTrue(self.panel.input.canInsertFromMimeData(data))
        self.panel.input.insertFromMimeData(data)
        self.assertEqual('', self.panel.input.toPlainText())
        self.assertEqual(1, len(self.panel.pending_pictures))
        self.assertFalse(self.panel.pictures_row.isHidden())
        path = self.panel.pending_pictures[0]
        self.panel.send('What is this?')
        wait_for(lambda: not self.panel.busy)
        self.assertEqual([path], self.fake.sent[0]['images'])
        self.assertEqual([path], self.panel.messages[0]['images'])
        self.assertEqual([], self.panel.pending_pictures)
        self.assertTrue(self.panel.pictures_row.isHidden())
        self.assertIn('<img', self.panel.transcript.toHtml())

    def test_a_picture_can_be_sent_on_its_own_or_taken_off(self):
        self.keep_here()
        first, second = [images.keep(picture()) for _ in range(2)]
        self.panel.add_pictures([first, second])
        self.panel.remove_picture(first)
        self.assertEqual([second], self.panel.pending_pictures)
        self.panel.send('')
        wait_for(lambda: not self.panel.busy)
        self.assertEqual([second], self.fake.sent[0]['images'])
        self.assertTrue(self.fake.sent[0]['content'])


if __name__ == '__main__':
    unittest.main()
