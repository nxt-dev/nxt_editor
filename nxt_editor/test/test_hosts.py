"""The host the editor runs in: found among the loaded modules, never
imported, and asked for its selection and its scene the same way in each.
"""
# Builtin
import os
import sys
import unittest
from unittest import mock

# Internal
from nxt_editor.integration import hosts

try:
    from nxt.constants import NXT_DCC_ENV_VAR
except ImportError:
    NXT_DCC_ENV_VAR = 'NXT_DCC'


def loaded(**modules):
    """Only these host modules loaded, by host key: maya=cmds..."""
    patch = mock.patch.dict(sys.modules)
    patch.start()
    for host in hosts.HOSTS:
        sys.modules.pop(host.module_name, None)
    for key, module in modules.items():
        host = [host for host in hosts.HOSTS if host.key == key][0]
        sys.modules[host.module_name] = module
    return patch


class Finding(unittest.TestCase):

    def setUp(self):
        environ = mock.patch.dict(os.environ)
        environ.start()
        self.addCleanup(environ.stop)
        os.environ.pop(NXT_DCC_ENV_VAR, None)

    def in_hosts(self, **modules):
        self.addCleanup(loaded(**modules).stop)

    def test_standalone_there_is_none(self):
        self.in_hosts()
        self.assertIsNone(hosts.current())
        self.assertEqual('', hosts.current_key())

    def test_a_host_is_known_by_its_module(self):
        self.in_hosts(maya=mock.Mock())
        self.assertIsInstance(hosts.current(), hosts.Maya)
        self.assertEqual('maya', hosts.current_key())

    def test_the_named_host_comes_first(self):
        # Maya's modules loaded by a tool inside Blender, say, or Blender's
        # module inside Maya: NXT_DCC says which it is.
        self.in_hosts(maya=mock.Mock(), blender=mock.Mock())
        self.assertIsInstance(hosts.current(), hosts.Blender)
        os.environ[NXT_DCC_ENV_VAR] = 'maya'
        self.assertIsInstance(hosts.current(), hosts.Maya)

    def test_the_name_counts_before_the_module_loads(self):
        self.in_hosts()
        os.environ[NXT_DCC_ENV_VAR] = 'Unreal'
        self.assertEqual('unreal', hosts.current_key())
        self.assertIsNone(hosts.current())


class Maya(unittest.TestCase):

    def setUp(self):
        self.cmds = mock.Mock()
        self.cmds.objExists.side_effect = lambda name: name != 'gone'
        self.host = hosts.Maya(self.cmds)

    def test_selection(self):
        self.cmds.ls.return_value = ['hip', 'knee']
        self.assertEqual(['hip', 'knee'], self.host.selected_names())
        self.assertEqual(['hip'], self.host.existing_names(['hip', 'gone']))
        self.assertEqual(['hip'], self.host.select_names(['hip', 'gone']))
        self.cmds.select.assert_called_with(['hip'], replace=True)
        self.host.select_names(['gone'])
        self.cmds.select.assert_called_with(clear=True)

    def test_nothing_selected(self):
        self.cmds.ls.return_value = None
        self.assertEqual([], self.host.selected_names())

    def test_a_failing_host_has_nothing(self):
        self.cmds.ls.side_effect = RuntimeError('busy')
        with self.assertLogs(hosts.logger, 'ERROR'):
            self.assertEqual([], self.host.selected_names())

    def test_scenes_are_maya_ascii(self):
        self.cmds.file.return_value = True
        self.assertEqual('.ma', self.host.scene_extension)
        self.assertTrue(self.host.scene_modified())
        self.cmds.file.assert_called_with(query=True, modified=True)
        self.host.new_scene()
        self.cmds.file.assert_called_with(new=True, force=True)
        self.host.save_scene('D:/out/arm.ma')
        self.assertEqual(self.cmds.file.call_args_list[-2:],
                         [mock.call(rename='D:/out/arm.ma'),
                          mock.call(save=True, type='mayaAscii',
                                    force=True)])


class Blender(unittest.TestCase):

    def setUp(self):
        self.bpy = mock.Mock()
        self.objects = []
        for name in ('hip', 'knee'):
            obj = mock.Mock()
            obj.name = name
            self.objects.append(obj)
        self.bpy.data.objects = self.objects
        self.objects[0].select_get.return_value = False
        self.objects[1].select_get.return_value = True
        self.view_layer = mock.Mock(objects=self.objects)
        self.bpy.context.view_layer = self.view_layer
        self.host = hosts.Blender(self.bpy)

    def test_selection(self):
        self.assertEqual(['knee'], self.host.selected_names())
        self.assertEqual(['hip'], self.host.existing_names(['hip', 'gone']))
        self.assertEqual(['hip'], self.host.select_names(['hip']))
        self.objects[0].select_set.assert_called_with(
            True, view_layer=self.view_layer)
        self.objects[1].select_set.assert_called_with(
            False, view_layer=self.view_layer)

    def test_selection_after_a_file_is_loaded(self):
        # The context of Blender's timers has no view layer then, so it
        # is the window's.
        self.bpy.context.view_layer = None
        self.bpy.context.window_manager.windows = [
            mock.Mock(view_layer=self.view_layer)]
        self.assertEqual(['knee'], self.host.selected_names())
        self.assertEqual(['hip'], self.host.select_names(['hip']))

    def test_scenes_are_blend_files(self):
        self.bpy.data.is_dirty = False
        self.assertEqual('.blend', self.host.scene_extension)
        self.assertFalse(self.host.scene_modified())
        self.host.new_scene()
        self.bpy.ops.wm.read_homefile.assert_called_once_with()
        self.host.save_scene('D:/out/arm.blend')
        self.bpy.ops.wm.save_as_mainfile.assert_called_once_with(
            filepath='D:/out/arm.blend')


class UnrealHost(unittest.TestCase):
    """With Unreal 5's subsystems, and Unreal 4's EditorLevelLibrary."""

    def actor(self, label):
        actor = mock.Mock()
        actor.get_actor_label.return_value = label
        return actor

    def unreal(self, subsystems=True):
        unreal = mock.Mock()
        self.actors = [self.actor('hip'), self.actor('knee')]
        self.library = mock.Mock()
        self.library.get_all_level_actors.return_value = self.actors
        self.library.get_selected_level_actors.return_value = self.actors[1:]
        self.library.new_level.return_value = True
        self.library.save_current_level.return_value = True
        if subsystems:
            unreal.get_editor_subsystem.return_value = self.library
        else:
            del unreal.get_editor_subsystem
            unreal.EditorLevelLibrary = self.library
        return hosts.Unreal(unreal)

    def test_selection_is_of_actors_by_label(self):
        for subsystems in (True, False):
            host = self.unreal(subsystems)
            self.assertEqual(['knee'], host.selected_names())
            self.assertEqual(['hip'], host.existing_names(['hip', 'gone']))
            self.assertEqual(['hip'], host.select_names(['hip', 'gone']))
            self.library.set_selected_level_actors.assert_called_with(
                self.actors[:1])

    def test_a_level_is_made_where_it_is_saved(self):
        host = self.unreal()
        assets = host.module.EditorAssetLibrary
        assets.does_asset_exist.return_value = False
        self.assertEqual('/Game/rigs/arm_v2',
                         host.scene_path('/Game/rigs', 'arm-v2'))
        host.new_scene('/Game/rigs/arm_v2')
        self.library.new_level.assert_called_once_with('/Game/rigs/arm_v2')
        host.save_scene('/Game/rigs/arm_v2')
        self.library.save_current_level.assert_called_once_with()

    def test_a_level_already_there_is_replaced(self):
        host = self.unreal()
        assets = host.module.EditorAssetLibrary
        assets.does_asset_exist.return_value = True
        assets.delete_asset.return_value = True
        utils = host.module.EditorLoadingAndSavingUtils
        host.new_scene('/Game/rigs/arm')
        utils.new_blank_map.assert_called_once_with(False)
        assets.delete_asset.assert_called_once_with('/Game/rigs/arm')
        self.library.new_level.assert_called_once_with('/Game/rigs/arm')

    def test_a_level_not_saved_is_a_blank_one(self):
        host = self.unreal()
        host.new_scene(None)
        host.module.EditorLoadingAndSavingUtils.new_blank_map            .assert_called_once_with(False)
        self.library.new_level.assert_not_called()

    def test_failing_to_make_or_save_is_an_error(self):
        host = self.unreal()
        host.module.EditorAssetLibrary.does_asset_exist.return_value = False
        self.library.new_level.return_value = False
        with self.assertRaises(RuntimeError):
            host.new_scene('/Game/rigs/arm')
        self.library.save_current_level.return_value = False
        with self.assertRaises(RuntimeError):
            host.save_scene('/Game/rigs/arm')

    def test_its_folders_are_its_contents(self):
        host = self.unreal()
        self.assertFalse(host.scenes_on_disk)
        self.assertEqual('/Game/rigs', host.scene_folder(' /Game/rigs/ '))
        self.assertTrue(host.scene_folder_problem('D:/rigs'))
        self.assertTrue(host.scene_folder_problem('rigs'))
        self.assertEqual('', host.scene_folder_problem('/Game/rigs'))
