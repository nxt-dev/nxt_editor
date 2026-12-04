"""Pictures sent to the AI Assistant with a message.

A picture attached, pasted or dropped into the message box is kept as a
PNG beside the chats, so a chat opened again still shows it and can send
it again. A message keeps the paths under 'images'. Each provider takes
pictures in its own form, made here from the message:

    anthropic(message)        Claude, by API key or Claude Code
    responses(message)        OpenAI's Responses API
    chat_completions(message) xAI and local servers

Claude Code and Codex are given every picture in the chat with the prompt
that carries the whole chat, see as_prompt.
"""
# Builtin
import base64
import os
import uuid

# External
from Qt import QtCore, QtGui

# Internal
from nxt_editor.ai.chats import CHATS_DIR

IMAGES_DIR = os.path.join(CHATS_DIR, 'images')
# The longest side sent. Larger pictures are scaled down by the providers
# anyway, and sending them only takes longer.
LONGEST = 1568
MEDIA_TYPE = 'image/png'
FILE_FILTER = 'Pictures (*.png *.jpg *.jpeg *.gif *.bmp *.webp *.tif *.tiff)'


def keep(image, folder=None):
    """Keep a picture to send, scaled down to LONGEST.

    :param image: a QImage, or the path of a picture file
    :param folder: where to keep it, IMAGES_DIR when None
    :return: the path it is kept at, or None when it is not a picture
    """
    if not isinstance(image, QtGui.QImage):
        image = QtGui.QImage(image)
    if image.isNull():
        return None
    if max(image.width(), image.height()) > LONGEST:
        image = image.scaled(LONGEST, LONGEST, QtCore.Qt.KeepAspectRatio,
                             QtCore.Qt.SmoothTransformation)
    folder = folder or IMAGES_DIR
    try:
        os.makedirs(folder, exist_ok=True)
    except OSError:
        return None
    path = os.path.join(folder, uuid.uuid4().hex + '.png')
    return path if image.save(path, 'PNG') else None


def present(message):
    """The pictures of a message that are still there to send."""
    return [path for path in message.get('images') or ()
            if os.path.isfile(path)]


def in_chat(messages):
    """Every picture in a chat, in the order they were sent."""
    return [path for message in messages for path in present(message)]


def encoded(path):
    with open(path, 'rb') as handle:
        return base64.b64encode(handle.read()).decode('ascii')


def data_url(path):
    return 'data:{};base64,{}'.format(MEDIA_TYPE, encoded(path))


def anthropic_block(path):
    return {'type': 'image', 'source': {'type': 'base64',
                                        'media_type': MEDIA_TYPE,
                                        'data': encoded(path)}}


def anthropic(message):
    """A message for Claude's Messages API."""
    pictures = present(message)
    if not pictures:
        return {'role': message['role'], 'content': message['content']}
    return {'role': message['role'],
            'content': [anthropic_block(path) for path in pictures] +
            [{'type': 'text', 'text': message['content']}]}


def responses(message):
    """A message for OpenAI's Responses API."""
    pictures = present(message)
    if not pictures:
        return {'role': message['role'], 'content': message['content']}
    return {'role': message['role'],
            'content': [{'type': 'input_text', 'text': message['content']}] +
            [{'type': 'input_image', 'image_url': data_url(path)}
             for path in pictures]}


def chat_completions(message):
    """A message for an OpenAI style /chat/completions."""
    pictures = present(message)
    if not pictures:
        return {'role': message['role'], 'content': message['content']}
    return {'role': message['role'],
            'content': [{'type': 'text', 'text': message['content']}] +
            [{'type': 'image_url', 'image_url': {'url': data_url(path)}}
             for path in pictures]}


def as_prompt(messages):
    """The chat as one prompt, for Claude Code and Codex, which each take
    one: earlier turns go in front of the last message. A message sent
    with pictures says which of the pictures given with the prompt are
    its own."""
    count = [0]

    def text(message):
        pictures = len(present(message))
        if not pictures:
            return message['content']
        first = count[0] + 1
        count[0] += pictures
        which = ('picture {}'.format(first) if pictures == 1 else
                 'pictures {} to {}'.format(first, count[0]))
        return '{}\n\n(Sent with {} of those attached.)'.format(
            message['content'], which)

    if len(messages) == 1:
        return text(messages[0])
    lines = ['The chat so far:']
    for message in messages[:-1]:
        who = 'User' if message['role'] == 'user' else 'You'
        lines.append('{}: {}'.format(who, text(message)))
    lines.append('')
    lines.append('Answer this next message from the user:')
    lines.append(text(messages[-1]))
    return '\n\n'.join(lines)
