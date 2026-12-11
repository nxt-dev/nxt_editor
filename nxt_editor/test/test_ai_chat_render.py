"""How the AI Assistant panel shows the chat: blocks, Markdown, code and
links to the places it names."""
# Builtin
import os
import re
import shutil
import sys
import tempfile
import unittest

# External
from Qt import QtCore, QtGui, QtWidgets

# Internal
from nxt_editor.ai import chat_render
from nxt_editor.dockwidgets.syntax import PythonHighlighter

app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(sys.argv)
STYLES = PythonHighlighter.styles


def plain(html):
    """The text a user sees for html."""
    doc = QtGui.QTextDocument()
    doc.setHtml(html)
    return doc.toPlainText()


class CodeColors(unittest.TestCase):

    def test_python_is_colored_like_the_code_editor(self):
        out = chat_render.highlight_python(
            'def f(self):\n    # note\n    return "hi"')
        self.assertIn('<span style="color:{}">def</span>'.format(
            STYLES['keyword'][0]), out)
        self.assertIn('color:{};font-style:italic">self<'.format(
            STYLES['self'][0]), out)
        self.assertIn('color:{};font-style:italic"># note<'.format(
            STYLES['comment'][0]), out)
        self.assertIn('color:{}">&quot;hi&quot;<'.format(
            STYLES['string'][0]), out)

    def test_nxt_tokens_stand_out_in_strings(self):
        out = chat_render.highlight_python('x = "a_${side}"')
        self.assertIn('font-weight:bold">${side}<', out)

    def test_the_code_is_all_still_there(self):
        code = ('class A(object):\n    """Doc."""\n    x = [1, 2.5]\n\n'
                '    @property\n    def y(self):\n        return {"k": 1}\n')
        self.assertEqual(code, plain('<pre>{}</pre>'.format(
            chat_render.highlight_python(code))).rstrip('\n') + '\n')

    def test_unfinished_code_is_shown_plain(self):
        out = chat_render.highlight_python('x = """still coming')
        self.assertEqual('x = &quot;&quot;&quot;still coming', out)

    def test_html_in_code_is_not_run(self):
        out = chat_render.highlight_python('x = "<b>no</b>"')
        self.assertNotIn('<b>', out)

    def test_json_is_colored(self):
        out = chat_render.highlight_json('{"a": 1, "b": true}')
        self.assertIn(chat_render.COLORS['json_key'], out)
        self.assertIn(chat_render.COLORS['number'], out)


class MarkdownText(unittest.TestCase):

    def test_inline_formatting(self):
        out = chat_render.inline('**bold** *it* `code` ~~gone~~')
        self.assertIn('<b>bold</b>', out)
        self.assertIn('<i>it</i>', out)
        self.assertIn('code', out)
        self.assertIn(chat_render.COLORS['inline_code'], out)
        self.assertIn('<s>gone</s>', out)

    def test_inline_code_is_left_alone(self):
        out = chat_render.inline('`**not bold**`')
        self.assertNotIn('<b>', out)

    def test_links(self):
        out = chat_render.inline('[docs](https://example.com) and '
                                 'https://nxt.dev/x.')
        self.assertIn('<a href="https://example.com"', out)
        self.assertIn('<a href="https://nxt.dev/x"', out)

    def test_html_in_a_reply_is_shown_not_run(self):
        out = chat_render.markdown('<script>alert(1)</script>')
        self.assertNotIn('<script>', out)
        self.assertIn('&lt;script&gt;', out)

    def test_blocks(self):
        out = chat_render.markdown(
            '# Title\n\n- one\n- two\n\n1. first\n\n> quoted\n\n---\n\n'
            '```python\nx = 1\n```\nafter')
        text = plain(out)
        for piece in ('Title', 'one', 'two', 'first', 'quoted', 'x = 1',
                      'after'):
            self.assertIn(piece, text)
        self.assertIn('<ul', out)
        self.assertIn('<ol', out)
        self.assertIn('<hr>', out)
        self.assertIn(chat_render.COLORS['code_bg'], out)

    def test_a_fence_still_arriving_is_shown_as_code(self):
        out = chat_render.markdown('Here:\n```python\nx = 1')
        self.assertIn(chat_render.COLORS['code_bg'], out)
        self.assertIn('x', plain(out))


class Messages(unittest.TestCase):

    def test_who_said_it_is_shown(self):
        self.assertIn('You', plain(chat_render.user_html('hi')))
        reply = chat_render.reply_html('Claude · opus', 'hello')
        self.assertIn('Claude · opus', plain(reply))
        self.assertNotEqual(chat_render.COLORS['user_bg'],
                            chat_render.COLORS['reply_bg'])

    def test_changes_and_failures_have_their_own_blocks(self):
        out = chat_render.changes_html({'done': ['Made /a'],
                                        'failed': ['There is no node /b']})
        self.assertIn(chat_render.COLORS['done_bg'], out)
        self.assertIn(chat_render.COLORS['failed_bg'], out)
        text = plain(out)
        self.assertIn('Changed the graph', text)
        self.assertIn('Made /a', text)
        self.assertIn('There is no node /b', text)
        self.assertEqual('', chat_render.changes_html({}))


NODES = {'/rig', '/rig/arm', '/rig_workflow/file_io'}
ATTRS = {('/rig/arm', 'side')}


def links():
    return chat_render.Links(
        is_node=NODES.__contains__,
        has_attr=lambda path, name: (path, name) in ATTRS)


def hrefs(html):
    return re.findall(r'href="([^"]*)"', html)


class LinksToPlaces(unittest.TestCase):

    def test_node_paths_go_to_their_node(self):
        html = chat_render.markdown(
            'Look at /rig/arm and /rig_workflow/file_io.', links())
        self.assertEqual(['nxt-node:/rig/arm',
                          'nxt-node:/rig_workflow/file_io'], hrefs(html))
        self.assertEqual('Look at /rig/arm and /rig_workflow/file_io.',
                         plain(html))

    def test_a_node_path_in_code_goes_there_too(self):
        html = chat_render.inline('`/rig/arm`', links())
        self.assertEqual(['nxt-node:/rig/arm'], hrefs(html))

    def test_an_attribute_goes_to_its_node_and_attribute(self):
        html = chat_render.inline('Set /rig/arm.side.', links())
        self.assertEqual(['nxt-node:/rig/arm.side'], hrefs(html))
        self.assertEqual(('/rig/arm', 'side'),
                         chat_render.node_link('/rig/arm.side'))

    def test_an_attribute_it_lacks_links_only_the_node(self):
        html = chat_render.inline('/rig/arm.nope', links())
        self.assertEqual(['nxt-node:/rig/arm'], hrefs(html))
        self.assertEqual('/rig/arm.nope', plain(html))

    def test_what_is_not_there_stays_text(self):
        for text in ('/rig/leg', 'and/or', '1/2', '/rig/armx'):
            self.assertEqual([], hrefs(chat_render.inline(text, links())),
                             text)

    def test_files_and_folders_on_disk_open(self):
        folder = tempfile.mkdtemp(prefix='nxt_links_')
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        path = os.path.join(folder, 'rig.nxt')
        open(path, 'w').close()
        html = chat_render.inline('Saved {}, in {}'.format(path, folder),
                                  links())
        self.assertEqual([chat_render.file_url(path),
                          chat_render.file_url(folder)], hrefs(html))
        url = QtCore.QUrl(hrefs(html)[0])
        self.assertTrue(url.isLocalFile())
        self.assertTrue(os.path.samefile(path, url.toLocalFile()))

    def test_steps_and_changes_link_too(self):
        steps = chat_render.activity_html(
            [{'label': 'Read /rig/arm', 'kind': 'read', 'state': 'done'}],
            links())
        self.assertEqual(['nxt-node:/rig/arm'], hrefs(steps))
        changes = chat_render.changes_html({'done': ['Deleted /rig']},
                                           links())
        self.assertEqual(['nxt-node:/rig'], hrefs(changes))

    def test_without_links_nothing_is_linked(self):
        self.assertEqual([], hrefs(chat_render.markdown('/rig/arm')))


class Boxes(unittest.TestCase):
    """The chat puts each box in as a frame, so finds them in the HTML."""

    def test_boxes_are_found_with_what_is_in_them(self):
        steps = [{'label': 'Read /a', 'kind': 'read', 'state': 'done'}]
        reply = chat_render.reply_html(
            'Claude', 'Before\n\n```python\nx = 1\n```\n\nAfter', '',
            activity=steps)
        day = chat_render.day_html(1)
        found = chat_render.boxes(day + reply)
        self.assertEqual(day, found[0])
        message = found[1]
        self.assertIsInstance(message, chat_render.Box)
        self.assertEqual(chat_render.COLORS['reply_bg'], message.background)
        self.assertEqual((8, 0, 8), (message.padding, message.top,
                                     message.bottom))
        before, code, after = message.parts
        # A table that is not a box stays in the HTML.
        self.assertIn('<table cellpadding="1"', before)
        self.assertIn('Read /a', before)
        self.assertEqual(chat_render.COLORS['code_bg'], code.background)
        self.assertEqual((4, 4), (code.top, code.bottom))
        self.assertIn('x', plain(code.parts[0]))
        self.assertEqual('After', plain(after))
        self.assertEqual(2, len(found))


if __name__ == '__main__':
    unittest.main()
