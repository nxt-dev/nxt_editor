"""Starting the AI apps the editor runs, Claude Code and Codex, with what
went wrong said in words a user can act on."""
# Builtin
import errno

#: Windows' errors for a file that is no program it can run: a bad
#: program file, and one made for another kind of computer.
_NOT_A_PROGRAM = (193, 216)

#: What npm leaves in place of Claude Code's program when its install
#: script is skipped, as an update made without it does.
_PLACEHOLDER = b'native binary not installed'
#: Repairs that, as the placeholder itself says to.
NPM_REPAIR = ('npm i -g @anthropic-ai/claude-code '
              '--allow-scripts=@anthropic-ai/claude-code')


def start(popen, args, error, app_name, **kwargs):
    """popen(args, **kwargs), raising error with what to do when the app
    can not be started.

    :param error: the app's exception class
    :param app_name: what the app is called, such as Claude Code
    """
    try:
        return popen(args, **kwargs)
    except OSError as err:
        raise error(why(err, app_name, args[0]))


def is_placeholder(program):
    """True when program is npm's stand in for a program not downloaded."""
    try:
        with open(program, 'rb') as f:
            return _PLACEHOLDER in f.read(256)
    except (OSError, TypeError):
        return False


def why(err, app_name, program=None):
    """What the OSError err starting app_name means, and what to do.

    :param program: the file that was run, if known
    """
    if program and is_placeholder(program):
        return ('An update to {0} did not finish, so it can not start. '
                '{0} windows already open keep working until they close. '
                'To repair it, run: {1}'.format(app_name, NPM_REPAIR))
    if (getattr(err, 'winerror', None) in _NOT_A_PROGRAM or
            err.errno == errno.ENOEXEC):
        return ('{0} at {1} is not a program this computer can run. '
                'Install {0} again, then try again.'
                .format(app_name, program or 'its saved place'))
    if isinstance(err, FileNotFoundError):
        return ('{0} is no longer where it was installed. Install it '
                'again, then try again.'.format(app_name))
    return 'Could not start {}: {}'.format(app_name,
                                          err.strerror or err)
