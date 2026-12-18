# Built-in
import contextlib
import copy
import logging
import os
import time

# External
from Qt.QtWidgets import QUndoCommand

# Internal
from nxt_editor import backdrops
from nxt_editor import bookmarks
from nxt_editor import colors
from nxt_editor import user_dir
from nxt_editor import wires
from nxt_editor.reference_paths import stored_reference_path
from nxt import nxt_path
from nxt.nxt_layer import LAYERS, SAVE_KEY
from nxt.nxt_node import (INTERNAL_ATTRS, META_ATTRS, get_node_as_dict,
                          list_merger)
from nxt import nxt_io
from nxt import GRID_SIZE
import nxt_editor

logger = logging.getLogger(nxt_editor.LOGGER_NAME)


def processing(func):

    def wrapper(self):
        self.model.processing.emit(True)
        func(self)
        self.model.processing.emit(False)
    return wrapper


def _kept_in(run_step):
    """redo or undo, with an error it raises logged rather than raised.

    Qt's undo stack calls them, and an error raised back into it took the
    whole application down, and the host the editor runs in with it. The
    graph is composited again after one, so what the editor shows is what
    the layers say, whatever the edit got through before it failed. Only
    the outermost call catches, so a command calling its base's step still
    stops where the error is.
    """
    def run(self):
        depth = self.__dict__.get('_step_depth', 0)
        self._step_depth = depth + 1
        model = getattr(self, 'model', None)
        builds = getattr(model, '_comp_builds', None)
        try:
            result = run_step(self)
            if (not depth and builds is not None and self.changes_comp and
                    model._comp_builds == builds):
                # Changed in place, not built again: exactly, for some.
                scope = getattr(self, 'patch_scope', None)
                with scope() if scope else contextlib.nullcontext():
                    model.mark_comp_patched()
            return result
        except Exception:
            if depth:
                raise
            logger.exception('"{}" failed'.format(self.text() or
                                                  type(self).__name__))
            try:
                self.model.update_comp_layer(rebuild=True)
            except Exception:
                self.model.mark_comp_patched()
                logger.exception('Compositing the graph again failed')
        finally:
            self._step_depth = depth
    run.__name__ = run_step.__name__
    run.__doc__ = run_step.__doc__
    run.kept_in = True
    return run


class NxtCommand(QUndoCommand):
    #: Whether it can change the comp, see StageModel.comp_is_exact.
    changes_comp = True

    def __init_subclass__(cls, **kwargs):
        super(NxtCommand, cls).__init_subclass__(**kwargs)
        for name in ('redo', 'undo'):
            step = cls.__dict__.get(name)
            if step is not None and not getattr(step, 'kept_in', False):
                setattr(cls, name, _kept_in(step))

    def __init__(self, model):
        super(NxtCommand, self).__init__()
        self.model = model
        self.model.layer_saved.connect(self.reset_layer_effected)
        self._layers_effected_by_me = {}

    def _get_effects(self, layer_path):
        """Gets the effected state for a given layer with context to this
        command. Since a single command can effect layers in different ways.

        :param layer_path: string of layer real path
        :return: (bool, bool) | (first_effected_by_undo, first_effected_by_redo)
        """
        first_eff_by_undo = False
        first_eff_by_redo = False
        try:
            first_eff_by_undo = self._layers_effected_by_me[layer_path]['undo']
        except KeyError:
            pass
        try:
            first_eff_by_redo = self._layers_effected_by_me[layer_path]['redo']
        except KeyError:
            pass
        return first_eff_by_undo, first_eff_by_redo

    def reset_layer_effected(self, layer_just_saved):
        """When the model marks a layer as saved we reset the class attr
        `_first_effected_by_redo` to False. This makes sure the layer is
        properly marked as unsaved even if we undo an action after saving it.

        :param layer_just_saved: string of layer real path
        :return: None
        """
        eff_by_undo, eff_by_redo = self._get_effects(layer_just_saved)
        where_were_at = self.model.undo_stack.index()
        cur_cmd = self.model.undo_stack.command(max(0, where_were_at - 1))
        if cur_cmd is self:
            return
        if layer_just_saved in self._layers_effected_by_me:
            if eff_by_undo:
                # This command has already been marked as undo effects the
                # layer, meaning the layer has been saved and the undo queue
                # was moved to an index before this command and the same
                # layer was saved again.
                eff_by_redo = True
                eff_by_undo = False
            else:
                # Now the undo of this command  effects the layer not the redo
                eff_by_redo = False
                eff_by_undo = True
        self._layers_effected_by_me[layer_just_saved] = {'undo': eff_by_undo,
                                                         'redo': eff_by_redo}

    def redo_effected_layer(self, layer_path):
        """Adds layer to the model's set of effected (unsaved) layers. If
        this command was the first to effect the layer we mark it as such
        by setting the class attr `_first_effected_by_redo` to True.

        :param layer_path: string of layer real path
        :return: None
        """
        layer_unsaved = layer_path in self.model.effected_layers
        eff_by_undo, eff_by_redo = self._get_effects(layer_path)
        if not eff_by_undo and layer_unsaved:
            return
        if not eff_by_undo:
            self._layers_effected_by_me[layer_path] = {'undo': False,
                                                       'redo': True}
            self.model.effected_layers.add(layer_path)
        else:
            # Layer was saved and then undo was called, thus this redo has a
            # net zero effect on the layer
            try:
                self.model.effected_layers.remove(layer_path)
            except KeyError:  # Removed by a save action
                pass

    def undo_effected_layer(self, layer_path):
        """Removes layer from the model's set of effected (unsaved) layers.
        If the layer is not marked as effected in the model we mark it as
        effected. This case happens when undo is called after a layer is saved.

        :param layer_path: string of layer real path
        :return: None
        """
        eff_by_undo, eff_by_redo = self._get_effects(layer_path)
        layer_saved = layer_path not in self.model.effected_layers
        if layer_saved:
            eff_by_undo = True
            # Set redo to False since now its been saved & the undo effects it
            eff_by_redo = False
            self.model.effected_layers.add(layer_path)
        elif eff_by_redo:
            try:
                self.model.effected_layers.remove(layer_path)
            except KeyError:  # Removed by a save action
                pass
        self._layers_effected_by_me[layer_path] = {'undo': eff_by_undo,
                                                   'redo': eff_by_redo}


class AddNode(NxtCommand):

    """Add a node to the graph"""

    def __init__(self, name, data, parent_path, pos, model, layer_path):
        super(AddNode, self).__init__(model)
        self.name = name
        self.data = data
        self.parent_path = parent_path
        self.layer_path = layer_path
        self.stage = model.stage

        # command data
        self.pos = pos or [0.0, 0.0]
        self.prev_selection = self.model.selection

        # resulting node
        self.node_path = None
        self.created_node_paths = []

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        dirty_nodes = []
        # delete any created nodes
        for node_path in self.created_node_paths:
            node = layer.lookup(node_path)
            if node is not None:
                _, dirty = self.stage.delete_node(node, layer,
                                                  remove_layer_data=False)
                dirty_nodes += dirty
        node = layer.lookup(self.node_path)
        source_layer = self.stage.get_node_source_layer(node)
        if source_layer.layer_idx() > 0:
            rm_layer_data = True
        else:
            rm_layer_data = False
        comp_layer = self.model.comp_layer
        if node is not None:
            # delete node
            _, dirty = self.stage.delete_node(node, layer,
                                              comp_layer=comp_layer,
                                              remove_layer_data=rm_layer_data)
            dirty_nodes += dirty
        dirty_nodes += self.created_node_paths
        dirty_nodes += [self.node_path]
        self.undo_effected_layer(self.layer_path)
        self.model.nodes_changed.emit(tuple(set(dirty_nodes)))
        self.model.announce_comp_changed()
        self.model.selection = self.prev_selection

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        self.created_node_paths = []
        dirty_nodes = []
        nodes, dirty = self.stage.add_node(name=self.name, data=self.data,
                                           parent=self.parent_path,
                                           layer=layer.layer_idx(),
                                           comp_layer=self.model.comp_layer)
        dirty_nodes += dirty
        self.node_path = layer.get_node_path(nodes[0])
        self.model._set_node_pos(node_path=self.node_path, pos=self.pos,
                                 layer=layer)
        self.model.nodes_changed.emit(tuple(set(dirty_nodes)))
        self.model.announce_comp_changed()
        self.model.selection = [self.node_path]
        self.redo_effected_layer(layer.real_path)
        self.setText('Added node: {}'.format(self.node_path))


class DeleteNode(NxtCommand):

    def __init__(self, node_path, model, layer_path, other_removed_nodes):
        """Delete node from the layer at the layer path and the comp layer.
        It is important to note that the other_removed_nodes
        list must be shared by other DeleteNode commands in a command macro.
        The list will be mutated by the stage as it deletes node, this
        behavior is depended upon!
        :param node_path: String of node path
        :param model: StageModel
        :param layer_path: String of layer realpath
        :param other_removed_nodes: list of node paths that will be deleted
        in this event loop.
        """
        super(DeleteNode, self).__init__(model)
        self.layer_path = layer_path
        self.stage = model.stage
        # get undo data
        self.prev_selection = self.model.selection
        self.prev_starts = []
        self.prev_breaks = {}
        self.node_path = node_path
        self.node_data = {}
        self.others = other_removed_nodes

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        comp_layer = self.model.comp_layer
        parent = self.node_data['parent']
        # We don't want to fix names because we know this node should be
        # named what it was named when it was deleted
        new_nodes, dirty = self.stage.add_node(name=self.node_data['name'],
                                               data=self.node_data['save_dict'],
                                               parent=parent,
                                               layer=layer.layer_idx(),
                                               comp_layer=comp_layer,
                                               fix_names=False)
        if self.node_data['break']:
            self.model._add_breakpoint(self.node_path, layer)
            self.model._add_breakpoint(self.node_path, self.stage.top_layer)
        if self.node_data['start']:
            self.model._add_start_node(self.node_path, layer)
        # restore layer data
        pos = self.node_data.get('pos')
        touched = [layer.real_path]
        if pos:
            self.model.top_layer.positions[self.node_path] = pos
            # This might be a bug? We don't touch the top layer in redo...
            if self.stage.top_layer.real_path not in touched:
                touched.append(self.stage.top_layer.real_path)
        attr_display = self.node_data.get('attr_display')
        if attr_display is not None:
            self.model._set_attr_display_state(self.node_path, attr_display)
        user_dir.breakpoints = self.prev_breaks
        ancestor_tuple = self.node_data.get('ancestor_child_order')
        if ancestor_tuple:
            ancestor_path, ancestor_child_order = ancestor_tuple
            ancestor = layer.lookup(ancestor_path)
            if ancestor:
                setattr(ancestor, INTERNAL_ATTRS.CHILD_ORDER,
                        ancestor_child_order)
        self.model.selection = self.prev_selection
        # Fixme: Does not account for rebuilding proxy nodes for the dirty nodes
        dirty_set = tuple(set(dirty))
        # Once per layer: a second call finds the layer just put back to
        # saved and takes that as the undo changing it, so the layer
        # stayed striped after the delete was undone.
        for layer_path in touched:
            self.undo_effected_layer(layer_path)
        if dirty_set != (self.node_path,):
            self.model.update_comp_layer(rebuild=True)
        else:
            self.model.nodes_changed.emit(dirty_set)
            self.model.announce_comp_changed()

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        comp_layer = self.model.comp_layer
        self.node_data = {}
        self.prev_starts = self.model.get_start_nodes(layer)
        self.prev_breaks = user_dir.breakpoints
        dirty_nodes = []
        node = layer.lookup(self.node_path)
        # get node info
        parent = getattr(node, INTERNAL_ATTRS.PARENT_PATH)
        name = getattr(node, INTERNAL_ATTRS.NAME)
        is_break = self.model.get_is_node_breakpoint(self.node_path, layer)

        self.node_data = {'parent': parent, 'name': name,
                          'pos': self.model.get_node_pos(self.node_path),
                          'break': is_break}
        closest_ancestor = layer.ancestors(self.node_path)
        if closest_ancestor:
            closest_ancestor = closest_ancestor[0]
        else:
            closest_ancestor = None
        closest_ancestor_path = layer.get_node_path(closest_ancestor)
        if closest_ancestor_path:
            ancestor_child_order = getattr(closest_ancestor,
                                           INTERNAL_ATTRS.CHILD_ORDER)
            self.node_data['ancestor_child_order'] = (closest_ancestor_path,
                                                      ancestor_child_order[:])
        # Attr display data
        attr_display = self.model.get_attr_display_state(self.node_path)
        if attr_display is not None:
            self.node_data['attr_display'] = attr_display
        # get layer data
        is_start = self.model.get_is_node_start(self.node_path, layer)
        self.node_data['start'] = is_start
        self.node_data['save_dict'] = get_node_as_dict(node)

        if self.node_data['break']:
            self.model._remove_breakpoint(self.node_path, layer)
            self.model._remove_breakpoint(self.node_path, self.stage.top_layer)
        if self.node_data['start']:
            self.model._remove_start_node(self.node_path, layer)
        node = layer.lookup(self.node_path)
        source_layer = self.stage.get_node_source_layer(node)
        if source_layer.layer_idx() > 0:
            rm_layer_data = True
        else:
            rm_layer_data = False
        for p in self.others[:]:
            self.others += comp_layer.get_node_dirties(p)
        _, dirty = self.stage.delete_node(node, layer,
                                          comp_layer=comp_layer,
                                          remove_layer_data=rm_layer_data,
                                          other_removed_nodes=self.others)
        dirty_nodes += dirty + [self.node_path]
        if self.node_path in self.model.selection:
            fix_selection = self.model.selection[:]
            fix_selection.remove(self.node_path)
            self.model.selection = fix_selection
        self.model.nodes_changed.emit(tuple(set(dirty_nodes)))
        # delete_node keeps the comp layer's nodes right on its own, but the
        # build view listens for the comp layer changing rather than for
        # nodes changing. Without this the deleted node stayed in the build,
        # looking like a ghost of something that no longer exists.
        self.model.announce_comp_changed()
        self.redo_effected_layer(layer.real_path)
        self.setText("Delete node: {}".format(self.node_path))


class SetNodeAttributeData(NxtCommand):

    """Set attribute value"""

    # Whether undo and redo mark the layer as changed. A command that runs
    # them the other way round marks the layer itself.
    marks_layer = True

    def __init__(self, node_path, attr_name, data, model, layer_path):
        super(SetNodeAttributeData, self).__init__(model)
        self.node_path = node_path
        self.nice_attr_name = attr_name
        self.attr_name = attr_name
        self.data = data
        self.stage = model.stage
        self.layer_path = layer_path
        self.created_node_paths = []
        self.remove_attr = False
        self.prev_data = {}
        self.recomp = attr_name in INTERNAL_ATTRS.REQUIRES_RECOMP
        self.return_value = None
        self.prev_selection = model.selection

    def name_change_needs_recomp(self, layer, comp, new_name):
        """Whether renaming this node has to rebuild the whole stage.

        A rename only changes what composites when another layer authors
        the path, or something derives its own path from this one. The
        stage already works that out to decide whether it can update the
        comp layer in place, so ask it rather than assume the worst.

        :param layer: SpecLayer the node is authored on
        :param comp: CompLayer being displayed
        :param new_name: name the node is being given
        :type new_name: str
        :rtype: bool
        """
        if not new_name:
            return True
        parent_path = nxt_path.get_parent_path(self.node_path)
        new_path = nxt_path.join_node_paths(parent_path, new_name)
        can_target, why = self.stage.can_rename_targeted(self.node_path,
                                                         new_path, layer,
                                                         comp)
        if not can_target:
            logger.debug('Rebuilding for rename of %s: %s'
                         % (self.node_path, why))
        return not can_target

    # Attributes that change what the graph will do, rather than what a
    # node looks like. The build view refreshes when the comp layer says it
    # changed, not when nodes do, so a change to one of these has to say so
    # or the build keeps describing the old execution order and has to be
    # recomposited by hand.
    BUILD_SHAPING_ATTRS = (INTERNAL_ATTRS.NAME,
                           INTERNAL_ATTRS.ENABLED,
                           INTERNAL_ATTRS.START_POINT,
                           INTERNAL_ATTRS.EXECUTE_IN,
                           INTERNAL_ATTRS.CHILD_ORDER,
                           INTERNAL_ATTRS.INSTANCE_PATH,
                           INTERNAL_ATTRS.PARENT_PATH)

    # Attributes the stage sets right in the comp, so the comp stays exact
    # and is not built again, when no instance is part of it: see
    # StageModel.child_order_stays_exact.
    EXACT_PATCH_ATTRS = (INTERNAL_ATTRS.CHILD_ORDER,)

    def patch_scope(self):
        """The scope to tell the views in: exact_patch for an edit that
        leaves the comp exact."""
        if (self.attr_name in self.EXACT_PATCH_ATTRS and
                not self.created_node_paths and not self.recomp and
                self.model.child_order_stays_exact(
                    self.node_path, self.child_order_now())):
            return self.model.exact_patch()
        return contextlib.nullcontext()

    def child_order_now(self):
        """The child order this edit leaves on the node's layer."""
        node = self.model.lookup_layer(self.layer_path).lookup(self.node_path)
        return getattr(node, INTERNAL_ATTRS.CHILD_ORDER, None) or []

    def apply_comp_change(self, dirties):
        """Tell the views what changed, rebuilding only if we have to.

        These edits are already applied to the comp layer in place. What
        is left is saying so: the graph listens for nodes changing, the
        build view for the comp layer changing, and an edit that alters
        the execution order has to reach both. Only the nodes it changed
        are named, so the views draw those again and not the whole graph.
        """
        with self.patch_scope():
            self._apply_comp_change(dirties)

    def _apply_comp_change(self, dirties):
        if self.recomp:
            self.model.update_comp_layer(rebuild=True)
            return
        if self.attr_name == INTERNAL_ATTRS.NAME:
            self.model.update_comp_layer(rebuild=False)
            return
        if (self.remove_attr or self.created_node_paths or
                self.attr_name in (INTERNAL_ATTRS.INSTANCE_PATH,
                                   INTERNAL_ATTRS.PARENT_PATH,
                                   INTERNAL_ATTRS.ENABLED)):
            self.model.nodes_changed.emit(dirties)
        else:
            changed_attrs = ()
            for dirty in dirties:
                changed_attrs += (nxt_path.make_attr_path(dirty,
                                                          self.attr_name),)
            self.model.attrs_changed.emit(changed_attrs)
        if self.attr_name in self.BUILD_SHAPING_ATTRS:
            self.model.update_comp_layer(rebuild=False,
                                         dirty=list(dict.fromkeys(dirties)))

    @processing
    def undo(self):
        start = time.time()
        layer = self.model.lookup_layer(self.layer_path)
        if self.marks_layer:
            self.undo_effected_layer(layer.real_path)
        comp = self.model.comp_layer
        dirties = [self.node_path]
        # delete any created nodes
        for node_path in self.created_node_paths:
            n = layer.lookup(node_path)
            if n is not None:
                self.stage.delete_node(n, layer=layer, comp_layer=comp,
                                       remove_layer_data=False)
        n = layer.lookup(self.node_path)
        if n is not None:
            if self.remove_attr:
                self.stage.delete_node_attr(n, self.attr_name)
                dirties += comp.get_node_dirties(self.node_path)
            else:
                if (self.attr_name == INTERNAL_ATTRS.NAME
                        and not self.created_node_paths):
                    prev_name = self.prev_data.get(META_ATTRS.VALUE)
                    self.recomp = self.name_change_needs_recomp(layer, comp,
                                                                prev_name)
                result = self.stage.node_setattr_data(node=n,
                                                      attr=self.attr_name,
                                                      layer=layer, create=False,
                                                      comp_layer=comp,
                                                      **self.prev_data)
                if self.attr_name in (INTERNAL_ATTRS.INSTANCE_PATH,
                                      INTERNAL_ATTRS.ENABLED):
                    dirties += result
        if self.attr_name in INTERNAL_ATTRS.ALL:
            dirties += comp.get_node_dirties(self.node_path)
        changed_attrs = ()
        for dirty in dirties:
            attr_path = nxt_path.make_attr_path(dirty, self.attr_name)
            changed_attrs += (attr_path,)
        self.apply_comp_change(dirties)
        if not self.recomp:
            changed = tuple([self.node_path] + self.created_node_paths)
            with self.patch_scope():
                self.model.nodes_changed.emit(changed)
        self.model.selection = self.prev_selection
        # undo_debug(self, start)

    @processing
    def redo(self):
        # start = time.time()
        created_node = False
        self.prev_selection = self.model.selection
        layer = self.model.lookup_layer(self.layer_path)
        if self.marks_layer:
            self.redo_effected_layer(layer.real_path)
        comp = self.model.comp_layer
        self.remove_attr = False
        self.created_node_paths = []
        # get the node
        node = layer.lookup(self.node_path)
        dirties = [self.node_path]
        if node is None:
            parent_path = nxt_path.get_parent_path(self.node_path)
            name = nxt_path.node_name_from_node_path(self.node_path)
            if self.attr_name in INTERNAL_ATTRS.ALL:
                self.return_value = INTERNAL_ATTRS.as_save_key(self.attr_name)
                attr_data = {self.return_value: self.data.get(META_ATTRS.VALUE)}
            else:
                attr_data = {nxt_io.SAVE_KEY.ATTRS: {self.attr_name: self.data}}
                self.return_value = self.attr_name
            _, dirties = self.stage.add_node(name=name, data=attr_data,
                                             parent=parent_path,
                                             layer=layer.layer_idx(),
                                             comp_layer=comp,
                                             fix_names=False)
            # Fixme: Targeted parenting would avoid the need for a recomp
            if layer.descendants(self.node_path):
                self.recomp = True
            created_node = True
            self.created_node_paths += [self.node_path]
            node = layer.lookup(self.node_path)
        self.prev_data = self.stage.get_node_attr_data(node, self.attr_name,
                                                       layer, quiet=True)
        if self.prev_data:
            self.prev_data = copy.deepcopy(self.prev_data)
        # set attribute value this also adds the attribute if it does not exist
        if not self.stage.node_attr_exists(node, self.attr_name):
            self.remove_attr = True
        if not created_node:
            if self.attr_name == INTERNAL_ATTRS.NAME:
                new_name = self.data.get(META_ATTRS.VALUE)
                self.recomp = self.name_change_needs_recomp(layer, comp,
                                                            new_name)
            self.return_value = self.stage.node_setattr_data(node,
                                                             self.attr_name,
                                                             layer=layer,
                                                             create=True,
                                                             comp_layer=comp,
                                                             **self.data)
            if self.attr_name in (INTERNAL_ATTRS.INSTANCE_PATH,
                                  INTERNAL_ATTRS.ENABLED):
                dirties += self.return_value
        if self.attr_name in INTERNAL_ATTRS.ALL:
            # TODO: Some functions already calculated the dirty nodes,
            #  do we really need to do it again here?
            dirties += comp.get_node_dirties(self.node_path)
        self.apply_comp_change(dirties)
        attr_path = nxt_path.make_attr_path(self.node_path, self.nice_attr_name)
        val = str(self.data.get(META_ATTRS.VALUE))
        self.setText("Set {} to {}".format(attr_path, val))
        # redo_debug(self, start)


class SetNodeAttributeValue(SetNodeAttributeData):
    def __init__(self, node_path, attr_name, value, model, layer_path):
        data = {META_ATTRS.VALUE: value}
        super(SetNodeAttributeValue, self).__init__(node_path, attr_name, data,
                                                    model, layer_path)


class RenameNode(SetNodeAttributeValue):

    """Rename node"""
    def __init__(self, node_path, name, model, layer_path):
        self.old_node_path = node_path
        layer = model.lookup_layer(layer_path)
        parent_path = nxt_path.get_parent_path(node_path)
        new_name = model.stage.get_unique_node_name(name=name, layer=layer,
                                                    parent_path=parent_path,
                                                    layer_only=True)
        super(RenameNode, self).__init__(node_path, INTERNAL_ATTRS.NAME,
                                         new_name, model, layer_path)

    def undo(self):
        self.model.about_to_rename.emit()
        self.prev_data['force'] = True
        super(RenameNode, self).undo()
        self.node_path = self.old_node_path
        self.model.selection = [self.node_path]

    def redo(self):
        self.model.about_to_rename.emit()
        super(RenameNode, self).redo()
        self.node_path = self.return_value
        self.model.selection = [self.node_path]
        if self.model.get_is_node_start(self.node_path, self.model.comp_layer):
            self.model.starts_changed.emit(self.model.get_start_nodes())
        self.setText("{} renamed to {}".format(self.old_node_path,
                                               self.return_value))


class DuplicateNodes(NxtCommand):

    """Duplicate nodes on this graph"""

    def __init__(self, node_paths, descendants, model, source_layer_path,
                 target_layer_path):
        # TODO: We should make another base command class that can be used to
        #  set multiple attr's data. That way duplicate can just be a
        #  setattr. The way it works now we can only set one attr's data at a
        #  time and duplicate needs to get local + INTERNAL number of attrs.
        super(DuplicateNodes, self).__init__(model)
        self.node_paths = node_paths
        self.descendants = descendants
        self.source_layer_path = source_layer_path
        self.target_layer_path = target_layer_path
        self.stage = model.stage

        # get undo data
        self.prev_selection = self.model.selection

        # resulting nodes
        self.new_node_paths = []

    @processing
    def undo(self):
        target_layer = self.model.lookup_layer(self.target_layer_path)
        # delete duplicated nodes
        for node_path in self.new_node_paths:
            n = target_layer.lookup(node_path)
            if n is not None:
                self.stage.delete_node(n, target_layer,
                                       remove_layer_data=True)

        self.model.selection = self.prev_selection
        self.model.update_comp_layer(rebuild=True)
        self.undo_effected_layer(target_layer.real_path)

    @processing
    def redo(self):
        new_selection = []
        self.new_node_paths = []
        source_layer = self.model.lookup_layer(self.source_layer_path)
        target_layer = self.model.lookup_layer(self.target_layer_path)
        self.redo_effected_layer(target_layer.real_path)
        for node_path in self.node_paths:
            node = source_layer.lookup(node_path)
            # duplicate node
            new, dirty = self.stage.duplicate_node(node=node,
                                                   layer=target_layer,
                                                   descendants=self.descendants)
            new_selection.append(target_layer.get_node_path(new[0]))

            # process new nodes
            for new_node in new:
                # add new node path to the list and emit model signal
                new_node_path = target_layer.get_node_path(new_node)
                self.new_node_paths += [new_node_path]
                # self.model.node_added.emit(new_node_path)

                # set position
                has_parent = self.model.node_has_parent(new_node_path,
                                                        target_layer)
                if not has_parent and new_node_path != node_path:
                    pos = self.model.get_node_pos(node_path)
                    pos = [pos[0] + 20, pos[1] + 20]
                    self.model._set_node_pos(new_node_path, pos,
                                             layer=target_layer)

        self.model.selection = new_selection
        self.model.update_comp_layer(rebuild=True)
        if len(self.node_paths) == 1:
            nodes_str = self.node_paths[0]
        else:
            nodes_str = 'nodes'
        self.setText('Duplicated {}'.format(nodes_str))


class InstanceNode(SetNodeAttributeValue):

    """Instance nodes on this graph"""

    def __init__(self, node_path, model, source_layer_path, target_layer_path):
        src_name = nxt_path.node_name_from_node_path(node_path)
        parent_path = nxt_path.get_parent_path(node_path)
        new_name = model.stage.get_unique_node_name(src_name,
                                                    model.comp_layer,
                                                    parent_path=parent_path)
        new_path = nxt_path.join_node_paths(parent_path, new_name)
        self.new_path = new_path
        super(InstanceNode, self).__init__(new_path,
                                           INTERNAL_ATTRS.INSTANCE_PATH,
                                           node_path, model, target_layer_path)

    def redo(self):
        node_path = self.data.get(META_ATTRS.VALUE)
        layer = self.model.lookup_layer(self.layer_path)
        new_pos = self.model.get_pos_offset(node_path, (GRID_SIZE * 16, 0),
                                            layer)
        self.model._set_node_pos(self.new_path, new_pos, layer)
        super(InstanceNode, self).redo()
        self.return_value = self.new_path
        self.setText('Instanced {}'.format(self.data.get(META_ATTRS.VALUE)))


class SetNodesPosition(NxtCommand):

    """Move nodes"""
    changes_comp = False

    def __init__(self, node_positions, model, layer_path):
        super(SetNodesPosition, self).__init__(model)
        self.model = model
        self.layer_path = layer_path
        self.new_positions = node_positions
        self.old_positions = {}
        for path in self.new_positions.keys():
            self.old_positions[path] = model.get_node_pos(path)

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        for node_path, old_pos in self.old_positions.items():
            self.model._set_node_pos(node_path=node_path,
                                     pos=old_pos, layer=layer)
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        delta_str = None
        layer = self.model.lookup_layer(self.layer_path)
        for node_path, new_pos in self.new_positions.items():
            self.model._set_node_pos(node_path=node_path,
                                     pos=new_pos, layer=layer)
            if not delta_str:
                pos = new_pos
                prev_pos = self.old_positions[node_path]
                # Only letting it set text once, relying on consistent delta.
                x_delta = pos[0] - prev_pos[0]
                y_delta = pos[1] - prev_pos[1]
                delta_str = '{}, {}'.format(x_delta, y_delta)
                if len(self.new_positions) == 1:
                    nodes_str = node_path
                else:
                    nodes_str = 'nodes'
                self.setText('Move {} {}'.format(nodes_str, delta_str))
        self.redo_effected_layer(layer.real_path)


class PushNodePositions(NxtCommand):

    """Write where nodes are shown onto one layer's own positions."""
    changes_comp = False

    def __init__(self, node_positions, model, layer_path, text):
        """
        :param node_positions: {root node path: [x, y]}
        """
        super(PushNodePositions, self).__init__(model)
        self.layer_path = layer_path
        self.new = copy.deepcopy(node_positions)
        layer = model.lookup_layer(layer_path)
        # What the layer itself had, None where it had nothing, so undo
        # takes away what it did not have rather than leave a copy.
        self.old = {}
        for path in node_positions:
            old = layer.positions.get(path)
            self.old[path] = copy.deepcopy(old) if old is not None else None
        self.setText(text)

    def _write(self, positions):
        layer = self.model.lookup_layer(self.layer_path)
        for path, pos in positions.items():
            if pos is None:
                layer.positions.pop(path, None)
            else:
                layer.positions[path] = list(pos)
        return layer

    @processing
    def undo(self):
        self._write(self.old)
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        layer = self._write(self.new)
        self.redo_effected_layer(layer.real_path)


class SetLayerMetaData(NxtCommand):

    """Write node positions or collapse states onto one layer's own meta
    data, or take them off it. What the graph shows is then the strongest
    layer's, as when the graph is composited."""
    changes_comp = False

    def __init__(self, changes, model, layer_path, text):
        """
        :param changes: {'positions' or 'collapse': {node path: value, or
            None to take it off}}
        """
        super(SetLayerMetaData, self).__init__(model)
        self.layer_path = layer_path
        self.new = copy.deepcopy(changes)
        layer = model.lookup_layer(layer_path)
        # What the layer itself had, None where it had nothing, so undo
        # takes away what it did not have rather than leave a copy.
        self.old = {}
        for key, values in changes.items():
            own = getattr(layer, key)
            self.old[key] = {path: copy.deepcopy(own.get(path))
                             for path in values}
        self.setText(text)

    def _write(self, changes):
        model = self.model
        layer = model.lookup_layer(self.layer_path)
        comp = model.comp_layer
        for key, values in changes.items():
            own = getattr(layer, key)
            shown = getattr(comp, key)
            for path, value in values.items():
                if value is None:
                    own.pop(path, None)
                else:
                    own[path] = copy.deepcopy(value)
                strongest = model.strongest_meta(key, path)
                if strongest is None:
                    shown.pop(path, None)
                else:
                    shown[path] = copy.deepcopy(strongest)
            if key == 'positions':
                for path in values:
                    model.node_moved.emit(path, list(model.get_node_pos(path)))
            elif key == 'collapse':
                model.collapse_changed.emit(tuple(values))
        return layer

    @processing
    def undo(self):
        self._write(self.old)
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        layer = self._write(self.new)
        self.redo_effected_layer(layer.real_path)


class SetBackdrops(NxtCommand):

    """Add, change or remove backdrops on one layer."""
    changes_comp = False

    def __init__(self, changes, model, layer_path, text='Edit backdrop'):
        """
        :param changes: {id: record, None or backdrops.ABSENT}, see
            nxt_editor.backdrops.write
        """
        super(SetBackdrops, self).__init__(model)
        self.layer_path = layer_path
        self.new = copy.deepcopy(changes)
        layer = model.lookup_layer(layer_path)
        current = backdrops.layer_backdrops(layer)
        self.old = {}
        for backdrop_id in changes:
            self.old[backdrop_id] = copy.deepcopy(
                current.get(backdrop_id, backdrops.ABSENT))
        self.setText(text)

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        backdrops.write(layer, self.old)
        self.model.backdrops_changed.emit()
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        backdrops.write(layer, self.new)
        self.model.backdrops_changed.emit()
        self.redo_effected_layer(layer.real_path)


class SetBookmarks(NxtCommand):

    """Add, rename or remove camera bookmarks on one layer."""
    changes_comp = False

    def __init__(self, records, model, layer_path, text='Edit bookmarks'):
        """
        :param records: every bookmark the layer is to have, in order
        """
        super(SetBookmarks, self).__init__(model)
        self.layer_path = layer_path
        self.new = copy.deepcopy(list(records))
        layer = model.lookup_layer(layer_path)
        self.old = bookmarks.layer_bookmarks(layer)
        self.setText(text)

    def _write(self, records):
        layer = self.model.lookup_layer(self.layer_path)
        bookmarks.write(layer, records)
        self.model.bookmarks_changed.emit()
        return layer

    @processing
    def undo(self):
        self._write(self.old)
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        layer = self._write(self.new)
        self.redo_effected_layer(layer.real_path)


class SetWires(NxtCommand):

    """Change how lines are drawn on one layer: the graph's style, and the
    points lines are routed through."""
    changes_comp = False

    def __init__(self, model, layer_path, points=None, style=None,
                 text='Edit connection points', preference=None):
        """
        :param points: {line key: points, None or wires.ABSENT}, see
            nxt_editor.wires.write_points
        :param style: a wires style, wires.ABSENT, or None to leave it
        :param preference: a wires style to remember as the user's
            preference, put back as it was on undo, or None to leave it
        """
        super(SetWires, self).__init__(model)
        self.layer_path = layer_path
        layer = model.lookup_layer(layer_path)
        self.new_points = copy.deepcopy(points or {})
        current = wires.layer_points(layer)
        self.old_points = {}
        for key in self.new_points:
            self.old_points[key] = copy.deepcopy(
                current.get(key, wires.ABSENT))
        self.new_style = style
        self.old_style = wires.layer_style(layer)
        self.new_preference = preference
        self.old_preference = user_dir.user_prefs.get(
            user_dir.USER_PREF.CONNECTION_STYLE)
        self.setText(text)

    def _write(self, points, style, preference):
        layer = self.model.lookup_layer(self.layer_path)
        if points:
            wires.write_points(layer, points)
        if self.new_style is not None:
            wires.write_style(layer, style)
        if self.new_preference is not None:
            key = user_dir.USER_PREF.CONNECTION_STYLE
            if preference is None:
                if key in user_dir.user_prefs:
                    user_dir.user_prefs.pop(key)
            else:
                user_dir.user_prefs[key] = preference
        self.model.wires_changed.emit()
        return layer

    @processing
    def undo(self):
        self._write(self.old_points, self.old_style, self.old_preference)
        self.undo_effected_layer(self.layer_path)

    @processing
    def redo(self):
        layer = self._write(self.new_points, self.new_style,
                            self.new_preference)
        self.redo_effected_layer(layer.real_path)


class SetSelection(QUndoCommand):

    """Select Nodes and Connections"""
    def __init__(self, paths, model):
        super(SetSelection, self).__init__()
        self.new_paths = paths
        self.model = model
        self.prev_paths = self.model.selection

    def undo(self):
        self.model.selection = self.prev_paths

    def redo(self):
        self.model.selection = self.new_paths
        self.setText('Set selection: {}'.format(str(self.new_paths)))


class AddSelection(SetSelection):
    def __init__(self, paths, model):
        self.added_paths = paths
        curr_selection = model.selection
        new_paths = curr_selection + paths
        super(AddSelection, self).__init__(new_paths, model)

    def redo(self):
        super(AddSelection, self).redo()
        self.setText('Add {} to selection'.format(self.added_paths))


class RemoveFromSelection(SetSelection):
    def __init__(self, paths, model):
        self.rem_paths = paths
        new_selection = model.selection[:]
        for path in paths:
            try:
                new_selection.remove(path)
            except ValueError:
                continue
        super(RemoveFromSelection, self).__init__(new_selection, model)

    def redo(self):
        super(RemoveFromSelection, self).redo()
        self.setText('Remove {} from selection'.format(self.rem_paths))


class LocalizeNodes(NxtCommand):

    """Localize nodes"""

    def __init__(self, node_paths, model):
        super(LocalizeNodes, self).__init__(model)
        self.node_paths = node_paths
        self.model = model
        self.stage = model.stage
        self.prev_selection = self.model.selection
        self.prev_node_data = {}
        self.created_node_paths = []

    @processing
    def undo(self):
        for node_path in self.created_node_paths:
            n = self.model.target_layer.lookup(node_path)
            if n is not None:
                self.stage.delete_node(n, layer=self.model.target_layer,
                                       remove_layer_data=False)
        layers = [self.model.target_layer]
        for node_path, all_data in self.prev_node_data.items():
            apply_data = {}
            node = self.model.target_layer.lookup(node_path)
            if not node:
                continue
            data = all_data['data']
            child_order = all_data['data'].get('child_order', [])
            apply_data['child_order'] = child_order
            apply_data['attributes'] = data.get('attributes', {})
            attrs_to_keep = apply_data['attributes'].keys()
            apply_data['enabled'] = data.get('enabled')
            if data.get('instance'):
                apply_data['instance'] = data['instance']
            self.stage.transfer_node_data(node, self.model.target_layer,
                                          apply_data, self.model.comp_layer)
            local_attrs = self.stage.get_node_local_attr_names(node_path,
                                                               layers)
            for attr in local_attrs:
                if attr not in attrs_to_keep:
                    self.stage.delete_node_attr(node=node, attr_name=attr)
        self.model.update_comp_layer(rebuild=True)
        self.undo_effected_layer(layers[0].real_path)
        self.model.selection = self.prev_selection

    @processing
    def redo(self):
        self.prev_node_data = {}
        self.created_node_paths = []
        layer = self.model.target_layer
        for node_path in self.node_paths:
            node_data = {}
            display_node = self.model.comp_layer.lookup(node_path)
            if not display_node:
                continue
            # add node if it doesn't exist on the target layer
            target_node = self.model.target_layer.lookup(node_path)
            if not target_node:
                new_nodes, new_paths, dirty = _add_node_hierarchy(node_path,
                                                                  self.model,
                                                                  layer)
                target_node = new_nodes[-1]
                self.created_node_paths += new_paths
                # self.model.node_added.emit(node_path)
            # preserve original data
            node_data['data'] = get_node_as_dict(target_node)
            # localize source node
            self.stage.transfer_node_data(target_node, self.model.target_layer,
                                          display_node,
                                          self.model.comp_layer)

            self.prev_node_data[node_path] = node_data
        self.model.update_comp_layer(rebuild=bool(self.created_node_paths))
        self.redo_effected_layer(layer.real_path)
        self.model.selection = self.prev_selection
        if len(self.node_paths) == 1:
            path_str = self.node_paths[0]
        else:
            path_str = str(self.node_paths)
        self.setText('Localize {}'.format(str(path_str)))


class LocalizeUserAttr(SetNodeAttributeData):

    """Localize nodes"""

    def __init__(self, node_path, attr_name, model, layer_path):
        node = model.comp_layer.lookup(node_path)
        data = model.stage.get_node_attr_data(node, attr_name,
                                              model.comp_layer)
        if META_ATTRS.SOURCE in data:
            data.pop(META_ATTRS.SOURCE)
        super(LocalizeUserAttr, self).__init__(node_path, attr_name, data,
                                               model, layer_path)


class LocalizeCompute(SetNodeAttributeValue):

    """Localize nodes"""

    def __init__(self, node_path, model, layer_path):
        comp_layer = model.comp_layer
        display_node = comp_layer.lookup(node_path)
        code_lines = model.stage.get_node_code_lines(display_node, comp_layer)
        super(LocalizeCompute, self).__init__(node_path,
                                              INTERNAL_ATTRS.COMPUTE,
                                              code_lines, model, layer_path)

    def redo(self):
        super(LocalizeCompute, self).redo()
        self.setText("Localize compute on {}".format(self.node_path))


class LocalizeInstancePath(SetNodeAttributeValue):
    def __init__(self, node_path, model, layer_path):
        inst_path = model.get_node_instance_path(node_path, model.comp_layer,
                                                 expand=False)
        super(LocalizeInstancePath, self).__init__(node_path,
                                                   INTERNAL_ATTRS.INSTANCE_PATH,
                                                   inst_path, model, layer_path)

    def redo(self):
        super(LocalizeInstancePath, self).redo()
        self.setText("Localize instance path to {}".format(self.node_path))


class RevertInstancePath(SetNodeAttributeValue):
    def __init__(self, node_path, model, layer_path):
        super(RevertInstancePath, self).__init__(node_path,
                                                 INTERNAL_ATTRS.INSTANCE_PATH,
                                                 None, model, layer_path)

    def redo(self):
        super(RevertInstancePath, self).redo()
        self.setText("Revert instance path on {}".format(self.node_path))


class LocalizeExecPath(SetNodeAttributeValue):
    def __init__(self, node_path, model, layer_path):
        exec_path = model.get_node_exec_in(node_path)
        super(LocalizeExecPath, self).__init__(node_path,
                                               INTERNAL_ATTRS.EXECUTE_IN,
                                               exec_path, model, layer_path)

    def redo(self):
        super(LocalizeExecPath, self).redo()
        self.setText("Localize exec input on {}".format(self.node_path))


class RevertExecPath(SetNodeAttributeValue):
    def __init__(self, node_path, model, layer_path):
        super(RevertExecPath, self).__init__(node_path,
                                             INTERNAL_ATTRS.EXECUTE_IN, None,
                                             model, layer_path)

    def redo(self):
        super(RevertExecPath, self).redo()
        self.setText("Revert exec input on {}".format(self.node_path))


class RevertNode(DeleteNode):

    """Localize nodes"""

    def __init__(self, node_path, model, layer_path, others):
        super(RevertNode, self).__init__(node_path, model, layer_path, others)
        self.rebuild = False  # Tells the delete command not to re-comp
        self.created_node_paths = []
        self.node_path = node_path

    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        # Remove our created empty nodes
        for node_path in self.created_node_paths:
            n = layer.lookup(node_path)
            if n is not None:
                self.stage.delete_node(n, layer, remove_layer_data=False)
        super(RevertNode, self).undo()
        self.model.update_comp_layer(rebuild=True)
        self.model.selection = self.prev_selection

    def redo(self):
        self.created_node_paths = []
        super(RevertNode, self).redo()
        layer = self.model.lookup_layer(self.layer_path)
        # Re-create the node as an empty node
        new_nodes, new_paths, dirty = _add_node_hierarchy(self.node_path,
                                                          self.model, layer)
        self.created_node_paths += new_paths
        self.model.update_comp_layer(rebuild=bool(self.created_node_paths))
        self.model.selection = self.prev_selection
        self.setText('Revert {}'.format(self.node_path))


def refactor_attr_rename(stage):
    """Whether renaming an attr updates the tokens that point at it: on
    unless turned off in Preferences, and with an nxt_core that can."""
    return (hasattr(stage, 'get_attr_ref_changes') and
            user_dir.user_prefs.get(user_dir.USER_PREF.REFACTOR_ATTR_RENAME,
                                    True))


def refactor_instance_paths(stage):
    """Whether parenting nodes updates the instance paths that point at
    them: on unless turned off in Preferences, and with an nxt_core that
    can."""
    return (hasattr(stage, 'retarget_instance_paths') and
            user_dir.user_prefs.get(
                user_dir.USER_PREF.REFACTOR_INSTANCE_PATHS, True))


class ParentNodes(NxtCommand):

    """Parent Nodes"""

    def __init__(self, node_paths, parent_node_path, model):
        super(ParentNodes, self).__init__(model)
        self.parent_node_path = parent_node_path
        self.parent_node = None
        self.model = model
        self.stage = model.stage
        self.node_paths = node_paths
        # resulting nodes
        self.node_path_data = {}
        self.new_node_paths = []
        self.created_node_paths = []
        # get node selection for undo
        self.prev_selection = self.model.selection
        # get previous node data for all child nodes for undo
        self.prev_node_data = {}
        # Instance paths changed to follow the nodes, see
        # refactor_instance_paths
        self.instance_path_changes = []

    @processing
    def undo(self):
        layer = self.model.target_layer
        self.undo_effected_layer(layer.real_path)
        # Put the instance paths back while the nodes are still where they
        # were changed.
        if self.instance_path_changes:
            self.stage.apply_attr_ref_changes(self.instance_path_changes,
                                              layer, revert=True)
        self.instance_path_changes = []
        # undo parent
        common_parent_nodes = {}
        for old_path, node_data in self.prev_node_data.items():
            prev_parent_path = node_data['parent']
            prev_parent_node = layer.lookup(prev_parent_path)
            new_path = self.node_path_data[old_path]
            node = layer.lookup(new_path)
            if prev_parent_path not in list(common_parent_nodes.keys()):
                common_parent_nodes[prev_parent_path] = {node: old_path}
            else:
                common_parent_nodes[prev_parent_path][node] = old_path
            child_order_tuple = node_data.get(INTERNAL_ATTRS.CHILD_ORDER)
            if child_order_tuple:
                ancestor_path, child_order = child_order_tuple
                ancestor = layer.lookup(ancestor_path)
                if ancestor:
                    self.stage.set_node_child_order(ancestor, child_order,
                                                    layer)
            if new_path in list(self.model.top_layer.positions.keys()):
                source_layer = self.stage.get_node_source_layer(node)
                source_layer.positions.pop(new_path)
        for parent_path, nodes_dict in common_parent_nodes.items():
            self.stage.parent_nodes(nodes=list(nodes_dict.keys()),
                                    parent_path=parent_path,
                                    layer=layer)
        for parent_path, nodes_dict in common_parent_nodes.items():
            for node, old_path in nodes_dict.items():
                node_data = self.prev_node_data[old_path]
                # restore name
                prev_name = node_data['name']
                name = getattr(node, INTERNAL_ATTRS.NAME)
                if name != prev_name:
                    self.stage.set_node_name(node, name=prev_name,
                                             layer=layer, force=True)
                # restore position
                if self.parent_node_path != nxt_path.WORLD:
                    prev_pos = node_data['pos']
                    source_layer = self.stage.get_node_source_layer(node)
                    self.model._set_node_pos(old_path, prev_pos,
                                             layer=source_layer)
        # delete any created nodes
        for node_path in self.created_node_paths:
            node = layer.lookup(node_path)
            if node is not None:
                self.stage.delete_node(node, layer)
        idx = 0
        for old_node_path in self.node_paths:
            new_node_path = self.new_node_paths[idx]
            attr_state = self.model.remove_attr_display_state(new_node_path)
            if attr_state is not None:
                self.model._set_attr_display_state(old_node_path, attr_state)
            idx += 1
        self.model.update_comp_layer(rebuild=True)
        self.model.selection = self.prev_selection

    @processing
    def redo(self):
        self.prev_node_data = {}
        self.node_path_data = {}
        self.new_node_paths = []
        self.created_node_paths = []
        nodes = []
        layer = self.model.target_layer
        self.redo_effected_layer(layer.real_path)
        for node_path in self.node_paths:
            node = layer.lookup(node_path)
            name = getattr(node, INTERNAL_ATTRS.NAME)
            parent_path = getattr(node, INTERNAL_ATTRS.PARENT_PATH)
            self.stage.get_node_data(node, layer)
            node_data = self.stage.get_node_data(node, layer)
            node_data['pos'] = self.model.get_node_pos(node_path)
            node_data['name'] = name
            node_data['parent'] = parent_path
            parent_node = layer.lookup(parent_path)
            ancestor_path = parent_path
            child_order = []
            if parent_node:
                child_order = getattr(parent_node,
                                      INTERNAL_ATTRS.CHILD_ORDER)
            else:
                ancestors = layer.ancestors(node_path)
                if ancestors:
                    ancestor = ancestors[0]
                    ancestor_path = layer.get_node_path(ancestor)
                    child_order = self.stage.get_node_child_order(ancestor)
            node_data[INTERNAL_ATTRS.CHILD_ORDER] = [ancestor_path,
                                                     child_order]
            self.prev_node_data[node_path] = node_data
            nodes += [node]
        # get current node hierarchy information for each node. each node
        # path is placed in a list of descendants for each top node so when
        # they are un-parented each node can be placed visually beside it's
        # original top node.
        node_hierarchy_data = {}
        if self.parent_node_path is nxt_path.WORLD:
            for node_path in self.node_paths:
                node = layer.lookup(node_path)
                top_node = self.stage.get_top_node(node,
                                                   self.model.target_layer)
                if top_node is None:
                    top_node = node
                top_node_path = layer.get_node_path(top_node)
                top_node_descendant_list = node_hierarchy_data.get(top_node, [])
                top_node_descendant_list += [node]
                node_hierarchy_data[top_node_path] = top_node_descendant_list
            if not node_hierarchy_data:
                return
        # parent
        self.node_path_data = self.stage.parent_nodes(
            nodes, self.parent_node_path, layer,
            **self.model.comp_of_every_layer())
        self.new_node_paths = list(self.node_path_data.values())
        if refactor_instance_paths(self.stage):
            self.instance_path_changes = self.stage.retarget_instance_paths(
                self.node_path_data, layer)
        idx = 0
        for new_node_path in self.new_node_paths:
            old_node_path = self.node_paths[idx]
            attr_state = self.model.remove_attr_display_state(old_node_path)
            if attr_state is not None:
                self.model._set_attr_display_state(new_node_path, attr_state)
            # set position for un-parent
            if self.parent_node_path == nxt_path.WORLD:
                old_root = nxt_path.get_root_path(old_node_path)
                new_pos = self.model.get_pos_offset(old_root, (GRID_SIZE * 14,
                                                               GRID_SIZE),
                                                    self.model.top_layer)
                self.model._set_node_pos(new_node_path, new_pos, layer)
            idx += 1
        self.model.update_comp_layer(rebuild=True)

        self.model.selection = list(self.node_path_data.values())
        if len(self.node_paths) == 1:
            path_str = self.node_paths[0]
        else:
            path_str = str(self.node_paths)
        self.setText("Parent {} to {}".format(path_str, self.parent_node_path))


class AddAttribute(SetNodeAttributeData):

    """Add an attribute to a node."""

    def __init__(self, node_path, attr_name, value, model, layer_path):
        data = {META_ATTRS.VALUE: value}
        super(AddAttribute, self).__init__(node_path, attr_name, data,
                                           model, layer_path)

    def redo(self):
        super(AddAttribute, self).redo()
        self.remove_attr = True
        self.setText("Add {} attr to {}".format(self.attr_name,
                                                self.node_path))


class DeleteAttribute(AddAttribute):

    """Delete attribute on a node"""

    # Deleting runs adding backwards, and the layer bookkeeping run
    # backwards marked the layer and then unmarked it again, so taking an
    # attribute off left the layer looking saved.
    marks_layer = False

    def __init__(self, node_path, attr_name, model, layer_path):
        super(DeleteAttribute, self).__init__(node_path, attr_name, None,
                                              model, layer_path)
        # Get the data to be set if undo is called
        layer = self.model.lookup_layer(self.layer_path)
        node = layer.lookup(self.node_path)
        self.data = self.stage.get_node_attr_data(node, self.attr_name, layer)

    def undo(self):
        super(DeleteAttribute, self).redo()
        layer = self.model.lookup_layer(self.layer_path)
        self.undo_effected_layer(layer.real_path)

    def redo(self):
        # Overload remove attr here to insure attr is deleted
        self.remove_attr = True
        super(DeleteAttribute, self).undo()
        layer = self.model.lookup_layer(self.layer_path)
        self.redo_effected_layer(layer.real_path)
        self.setText("Remove {} attr from {}".format(self.attr_name,
                                                     self.node_path))


class RevertCompute(SetNodeAttributeValue):

    """Revert compute"""

    def __init__(self, node_path, model, layer_path):
        super(RevertCompute, self).__init__(node_path,
                                            INTERNAL_ATTRS.COMPUTE, [], model,
                                            layer_path)

    def redo(self):
        super(RevertCompute, self).redo()
        self.setText("Revert compute on {}".format(self.node_path))


class RenameAttribute(NxtCommand):

    """Rename attribute"""

    def __init__(self, node_path, attr_name, new_attr_name, model, layer_path):
        super(RenameAttribute, self).__init__(model)
        self.node_path = node_path
        self.attr_name = attr_name
        self.new_attr_name = new_attr_name
        self.model = model
        self.stage = model.stage
        self.layer_path = layer_path
        # Tokens changed to the new name, see refactor_attr_rename
        self.token_changes = []

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if self.token_changes:
            self.stage.apply_attr_ref_changes(self.token_changes, layer,
                                              revert=True)
        self.rename_attribute(layer, self.new_attr_name, self.attr_name,
                              rebuild=bool(self.token_changes))
        self.token_changes = []
        self.undo_effected_layer(layer.real_path)

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        self.token_changes = self.rename_attribute(
            layer, self.attr_name, self.new_attr_name,
            refactor=refactor_attr_rename(self.stage))
        self.redo_effected_layer(layer.real_path)

    def rename_attribute(self, layer, attr_name, new_attr_name,
                         refactor=False, rebuild=False):
        """:return: the token changes made, when refactoring"""
        node = layer.lookup(self.node_path)
        changes = []
        if refactor:
            changes = self.stage.rename_node_attr(
                node, attr_name, new_attr_name, layer, refactor=True,
                comp_layer=self.model.comp_layer) or []
        else:
            self.stage.rename_node_attr(node, attr_name, new_attr_name,
                                        layer)
        # Tokens on other nodes changed what they resolve to.
        self.model.update_comp_layer(rebuild=rebuild or bool(changes))
        old_name = nxt_path.make_attr_path(self.node_path, attr_name)
        new_name = nxt_path.make_attr_path(self.node_path, new_attr_name)
        self.setText("Rename {} to {}".format(old_name, new_name))
        return changes


class SetAttributeComment(SetNodeAttributeData):

    """Set attribute comment"""

    def __init__(self, node_path, attr_name, comment, model, layer_path):
        data = {META_ATTRS.as_save_key(META_ATTRS.COMMENT): comment}
        super(SetAttributeComment, self).__init__(node_path, attr_name, data,
                                                  model, layer_path)

    def redo(self):
        super(SetAttributeComment, self).redo()
        attr_path = nxt_path.make_attr_path(self.node_path, self.nice_attr_name)
        self.setText("Changed comment on {}".format(attr_path))


class SetCompute(SetNodeAttributeValue):

    """Set node code value"""

    def __init__(self, node_path, code_lines, model, layer_path):
        super(SetCompute, self).__init__(node_path,
                                         INTERNAL_ATTRS.COMPUTE,
                                         code_lines, model, layer_path)

    def redo(self):
        super(SetCompute, self).redo()
        self.setText("Changed compute on {}".format(self.node_path))


class SetNodeComment(SetNodeAttributeValue):

    """Set node comment"""

    def __init__(self, node_path, comment, model, layer_path):
        super(SetNodeComment, self).__init__(node_path,
                                             INTERNAL_ATTRS.COMMENT,
                                             comment, model, layer_path)

    def redo(self):
        super(SetNodeComment, self).redo()
        self.setText("Changed comment on {}".format(self.node_path))


class SetNodeInstance(SetNodeAttributeValue):

    """Set node instance"""

    def __init__(self, node_path, instance_path, model, layer_path):
        super(SetNodeInstance, self).__init__(node_path,
                                              INTERNAL_ATTRS.INSTANCE_PATH,
                                              instance_path, model, layer_path)

    def redo(self):
        super(SetNodeInstance, self).redo()
        txt = ("Set inst path on "
               "{} to {}".format(self.node_path,
                                 self.data.get(META_ATTRS.VALUE)))
        self.setText(txt)


class SetNodeEnabledState(SetNodeAttributeValue):

    """Set node enabled state"""

    def __init__(self, node_path, value, model, layer_path):
        super(SetNodeEnabledState, self).__init__(node_path,
                                                  INTERNAL_ATTRS.ENABLED,
                                                  value, model, layer_path)

    def redo(self):
        super(SetNodeEnabledState, self).redo()
        if self.data.get(META_ATTRS.VALUE):
            self.setText("Enabled {}".format(self.node_path))
        else:
            self.setText("Disabled {}".format(self.node_path))


class SetNodeCollapse(NxtCommand):

    """Set the node collapse state"""
    changes_comp = False

    def __init__(self, node_paths, value,
                 model, layer_path):
        super(SetNodeCollapse, self).__init__(model)
        self.node_paths = node_paths
        self.value = value
        self.model = model
        self.stage = model.stage
        self.layer_path = layer_path
        self.prev_values = {}

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        self.undo_effected_layer(layer.real_path)
        for node_path, prev_value in self.prev_values.items():
            layer.collapse[node_path] = prev_value
            self.model.comp_layer.collapse[node_path] = prev_value
        self.model.collapse_changed.emit(list(self.prev_values.keys()))

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        self.redo_effected_layer(layer.real_path)
        self.prev_values = {}
        for np in self.node_paths:
            self.prev_values[np] = self.model.get_node_collapse(np, layer)
        for node_path in self.node_paths:
            layer.collapse[node_path] = self.value
            self.model.comp_layer.collapse[node_path] = self.value

        self.model.collapse_changed.emit(list(self.prev_values.keys()))
        if len(self.node_paths) == 1:
            path_str = self.node_paths[0]
        else:
            path_str = str(self.node_paths)
        if self.value:
            self.setText("Collapsed {}".format(path_str))
        else:
            self.setText("Expanded {}".format(path_str))


class SetNodeExecuteSources(SetNodeAttributeValue):

    """Set node execute sources"""

    def __init__(self, node_path, exec_source, model, layer_path):
        super(SetNodeExecuteSources, self).__init__(node_path,
                                                    INTERNAL_ATTRS.EXECUTE_IN,
                                                    exec_source, model,
                                                    layer_path)

    def redo(self):
        super(SetNodeExecuteSources, self).redo()
        val = self.data.get(META_ATTRS.VALUE)
        if val is None:
            self.setText("Removed exec input for {}".format(self.node_path))
            return
        self.setText("Set {} exec input to {}".format(self.node_path, val))


class SetNodesAreSkipPoints(QUndoCommand):

    """Set nodes as skip points"""

    def __init__(self, node_paths, to_skip, layer_path, model):
        super(SetNodesAreSkipPoints, self).__init__()
        self.node_paths = node_paths
        self.to_skip = to_skip
        self.model = model
        self.layer_path = layer_path

    @processing
    def redo(self):
        if self.to_skip:
            func = self.model._add_skippoint
        else:
            func = self.model._remove_skippoint
        for node_path in self.node_paths:
            func(node_path, self.layer_path)
        self.model.nodes_changed.emit(tuple(self.node_paths))
        if len(self.node_paths) == 1:
            path_str = self.node_paths[0]
        else:
            path_str = "Multiple nodes"
        if self.to_skip:
            self.setText("Add skippoint to {}".format(path_str))
        else:
            self.setText("Remove skippoint from {}".format(path_str))

    @processing
    def undo(self):
        if not self.to_skip:
            func = self.model._add_skippoint
        else:
            func = self.model._remove_skippoint
        for node_path in self.node_paths:
            func(node_path, self.layer_path)


class SetCodePoints(QUndoCommand):

    """Set the lines of a node's code its line skip points or line
    breakpoints are on"""

    def __init__(self, kind, node_path, lines, layer_path, model):
        super(SetCodePoints, self).__init__()
        self.kind = kind
        self.node_path = node_path
        self.lines = sorted(set(lines))
        self.before = model.get_code_points(kind, node_path, layer_path)
        self.layer_path = layer_path
        self.model = model
        self.setText('Set line points on {}'.format(node_path))

    @processing
    def redo(self):
        self.model._write_code_points(self.kind, self.node_path, self.lines,
                                      self.layer_path)

    @processing
    def undo(self):
        self.model._write_code_points(self.kind, self.node_path,
                                      self.before, self.layer_path)


class SetNodeBreakPoint(QUndoCommand):

    """Set node as a break point"""

    def __init__(self, node_paths, value, model, layer_path):
        super(SetNodeBreakPoint, self).__init__()
        self.node_paths = node_paths
        self.value = value
        self.model = model
        self.layer_path = layer_path

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if not self.value:
            func = self.model._add_breakpoint
        else:
            func = self.model._remove_breakpoint
        for node_path in self.node_paths:
            func(node_path, layer)
        self.model.nodes_changed.emit(tuple(self.node_paths))

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if self.value:
            func = self.model._add_breakpoint
        else:
            func = self.model._remove_breakpoint
        for node_path in self.node_paths:
            func(node_path, layer)
        self.model.nodes_changed.emit(tuple(self.node_paths))
        if len(self.node_paths) == 1:
            path_str = self.node_paths[0]
        else:
            path_str = str(self.node_paths)
        if self.value:
            self.setText("Add breakpoint to {}".format(path_str))
        else:
            self.setText("Remove breakpoint from {}".format(path_str))


class ClearBreakpoints(QUndoCommand):

    """Clear all the breakpoints for a given layer"""

    def __init__(self, model, layer_path):
        super(ClearBreakpoints, self).__init__()
        self.model = model
        self.layer_path = layer_path
        self.prev_breaks = []

    @processing
    def undo(self):
        layer_path = self.model.lookup_layer(self.layer_path).real_path
        self.model._breaks(layer_path)[layer_path] = self.prev_breaks
        self.model.nodes_changed.emit(tuple(self.prev_breaks))
        self.model.breaks_changed.emit(self.prev_breaks)

    @processing
    def redo(self):
        layer_path = self.model.lookup_layer(self.layer_path).real_path
        breaks = self.model._breaks(layer_path)
        self.prev_breaks = breaks.get(layer_path, [])
        if layer_path in list(breaks.keys()):
            breaks.pop(layer_path)
        self.model.nodes_changed.emit(tuple(self.prev_breaks))
        self.model.breaks_changed.emit([])
        self.setText("Clear all breakpoints")


class SetNodeStartPoint(SetNodeAttributeValue):

    """Set this node as the execution start point"""

    def __init__(self, node_path, value, model, layer_path):
        super(SetNodeStartPoint, self).__init__(node_path,
                                                INTERNAL_ATTRS.START_POINT,
                                                value, model, layer_path)


class SetNodeChildOrder(SetNodeAttributeValue):

    """Set node child order"""

    def __init__(self, node_path, child_order, model, layer_path):
        super(SetNodeChildOrder, self).__init__(node_path,
                                                INTERNAL_ATTRS.CHILD_ORDER,
                                                child_order, model, layer_path)

    def redo(self):
        super(SetNodeChildOrder, self).redo()
        self.setText("Change child order on {}".format(self.node_path))


class SetLayerAlias(NxtCommand):

    """Set Layer Alias"""

    def __init__(self, alias, layer_path, model):
        super(SetLayerAlias, self).__init__(model)
        self.layer_path = layer_path
        self.alias = alias
        self.old_alias = ''
        self.model = model
        self.stage = model.stage

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            layer.set_alias(self.old_alias)
        else:
            layer.set_alias_over(self.old_alias)
        self.undo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_alias_changed.emit(self.layer_path)

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            self.old_alias = layer.get_alias(local=True)
            layer.set_alias(self.alias)
        else:
            self.old_alias = layer.get_alias(fallback_to_local=False)
            layer.set_alias_over(self.alias)
        self.redo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_alias_changed.emit(self.layer_path)
        self.setText("Set {} alias to {}".format(layer.filepath, self.alias))


def stored_for(file_path, parent_layer):
    """How a file picked from a menu is written into the layer above it.

    The same rule the Reference Editor uses: relative when the file sits
    beside that layer, whole otherwise, and whole when that layer has never
    been saved and so has no folder to be relative to.
    """
    real_path = getattr(parent_layer, 'real_path', None)
    layer_dir = os.path.dirname(real_path) if real_path else None
    return stored_reference_path(file_path, layer_dir)


class NewLayer(NxtCommand):

    """Add new layer"""

    def __init__(self, file_path, file_name, idx, model, chdir):
        super(NewLayer, self).__init__(model)
        self.new_layer_path = None
        self.model = model
        self.stage = model.stage
        self.insert_idx = idx
        self.file_path = file_path
        self.file_name = file_name
        self.chdir = chdir

    @processing
    def undo(self):
        new_layer = self.model.lookup_layer(self.new_layer_path)
        if new_layer in self.stage._sub_layers:
            self.undo_effected_layer(new_layer.parent_layer.real_path)
            self.stage.remove_sublayer(new_layer)
        self.model.update_comp_layer(rebuild=True)
        self.model.set_target_layer(LAYERS.TOP)
        self.undo_effected_layer(self.new_layer_path)
        self.model.layer_removed.emit(self.new_layer_path)

    @processing
    def redo(self):
        sub_layer_count = len(self.stage._sub_layers)
        if 0 < self.insert_idx <= sub_layer_count:
            parent_layer = self.stage._sub_layers[self.insert_idx - 1]
            self.redo_effected_layer(parent_layer.real_path)
        else:
            parent_layer = None
        layer_color_index = [str(k.name()) for k in colors.LAYER_COLORS]
        open_layer_colors = []
        for layer in self.stage._sub_layers:
            color = layer.color
            if color:
                color = color.lower()
            open_layer_colors += [color]
        layer_color = layer_color_index[0]
        for c in layer_color_index:
            if c not in open_layer_colors:
                layer_color = c
                break
        real_path = nxt_path.full_file_expand(self.file_path, start=self.chdir)
        layer_data = {"parent_layer": parent_layer,
                      SAVE_KEY.FILEPATH: stored_for(self.file_path,
                                                    parent_layer),
                      SAVE_KEY.REAL_PATH: real_path,
                      SAVE_KEY.COLOR: layer_color,
                      SAVE_KEY.ALIAS: self.file_name
                      }
        # A new layer over a file chosen to be replaced: the stage only
        # writes a layer that has no file yet.
        replaces = os.path.isfile(real_path)
        new_layer = self.stage.new_sublayer(layer_data=layer_data,
                                            idx=self.insert_idx)
        if replaces:
            new_layer.save()
        self.new_layer_path = new_layer.real_path
        self.redo_effected_layer(new_layer.real_path)
        # Fixme: The next 2 lines each build once
        self.model.update_comp_layer(rebuild=True)
        self.model.set_target_layer(self.new_layer_path)
        self.model.layer_added.emit(self.new_layer_path)
        self.setText("New layer {}".format(self.new_layer_path))


class ReferenceLayer(NxtCommand):
    """Refernce existing layer"""
    def __init__(self, file_path, idx, model, chdir):
        super(ReferenceLayer, self).__init__(model)
        self.model = model
        self.stage = model.stage
        self.insert_idx = idx
        self.file_path = file_path
        self.real_path = nxt_path.full_file_expand(self.file_path, chdir)

    @processing
    def undo(self):
        new_layer = self.model.lookup_layer(self.real_path)
        if new_layer in self.stage._sub_layers:
            self.undo_effected_layer(new_layer.parent_layer.real_path)
            self.stage.remove_sublayer(new_layer)
        self.model.set_target_layer(LAYERS.TOP)
        self.model.update_comp_layer(rebuild=True)
        self.model.layer_removed.emit(self.real_path)

    @processing
    def redo(self):
        sub_layer_count = len(self.stage._sub_layers)
        if 0 < self.insert_idx <= sub_layer_count:
            parent_layer = self.stage._sub_layers[self.insert_idx - 1]
            self.redo_effected_layer(parent_layer.real_path)
        else:
            parent_layer = None
        layer_data = nxt_io.load_file_data(self.real_path)
        extra_data = {"parent_layer": parent_layer,
                      "filepath": stored_for(self.file_path, parent_layer),
                      "real_path": self.real_path,
                      "alias": layer_data['name']
                      }
        layer_data.update(extra_data)
        self.stage.new_sublayer(layer_data=layer_data, idx=self.insert_idx)
        # Fixme: The next 2 lines each build once
        self.model.update_comp_layer(rebuild=True)
        self.model.set_target_layer(self.real_path)
        self.model.layer_added.emit(self.real_path)
        self.setText("Added reference to {}".format(self.real_path))


class ReloadLayers(NxtCommand):
    """Re-read layers from disk, replacing what is in memory.

    Reloading throws away unsaved work on the layers it is given; that is
    what it is for. What it replaces is kept, so this can be undone: the
    undo puts back exactly what each layer held, without going near the
    file, which by then may have changed again.

    A file that has come to reference something else since it was
    opened brings that with it, so which layers are loaded and the order
    they stack in can both change here.
    """

    def __init__(self, layer_paths, model):
        """
        :param layer_paths: real paths of the layers to reload
        :type layer_paths: list
        """
        super(ReloadLayers, self).__init__(model)
        self.model = model
        self.stage = model.stage
        self.layer_paths = list(layer_paths)
        # What the layers held before, filled in by the first redo.
        self.stash = {}
        # Which of them were unsaved before, so undoing a reload leaves
        # them marked the way they were.
        self.was_unsaved = []
        # The model's disk stamps for them before, see redo.
        self.old_stamps = {}

    def _layers(self):
        """The layers to reload that are still in the stage.

        By file rather than by layer: a file referenced from two places
        is loaded twice and is two layers in the stack, each holding its
        own copy of it. Refreshing one and not the other would leave the
        graph composited from that file as it was and as it is at once.
        """
        wanted = set(self.layer_paths)
        layers = [l for l in self.stage._sub_layers if l.real_path in wanted]
        for layer_path in wanted:
            if not any(l.real_path == layer_path for l in layers):
                logger.warning('Cannot reload "{}", it is no longer '
                               'loaded'.format(layer_path))
        return layers

    def _stack(self):
        """Which layers are loaded, in the order they stack."""
        return [l.real_path for l in self.stage._sub_layers]

    def _settle(self, reloaded, was_stacked):
        """Put the model back on its feet after layers have changed.

        Which layers are loaded can have changed, so the layer tree is
        told to start over before anything else happens: it hands out
        indices that point straight at layer objects, and a repaint
        against the old shape reaches for layers that are gone.

        Every node in the reloaded layers is a different object now, so
        the graph is composited and redrawn whole rather than by parts.
        Building through the display layer is what keeps a graph being
        looked at through a reference showing that reference.

        :param reloaded: real paths of the layers that were reloaded
        :param was_stacked: real paths of the layers that were loaded
            before, in the order they stacked
        """
        is_stacked = self._stack()
        for real_path in set(was_stacked) - set(is_stacked):
            self.model.layer_removed.emit(real_path)
        for real_path in set(is_stacked) - set(was_stacked):
            self.model.layer_added.emit(real_path)
        if is_stacked != was_stacked:
            # Catches the rest: the same layers stacked in a different
            # order, which changes whose opinion wins and which row
            # each one is on.
            self.model.layers_restacked.emit()
        loaded = self.stage._sub_layers
        if self.model.target_layer not in loaded:
            self.model.set_target_layer(LAYERS.TOP)
        display = self.model.display_layer
        if display not in loaded:
            display = self.stage.top_layer
        self.model.set_display_layer(display)
        # A file says what a layer is called, what color it is and
        # whether it is muted or soloed, so any of those can have come
        # back different and the layer tree is showing the old ones.
        still_loaded = tuple(p for p in reloaded if p in is_stacked)
        for layer_path in still_loaded:
            self.model.layer_alias_changed.emit(layer_path)
            self.model.layer_color_changed.emit(layer_path)
        self.model.layer_mute_changed.emit(still_loaded)
        self.model.layer_solo_changed.emit(still_loaded)

    @processing
    def redo(self):
        layers = self._layers()
        if not layers:
            self.setText('Reloaded nothing')
            return
        was_stacked = self._stack()
        self.stash = self.stage.reload_layers(layers)
        reloaded = list(self.stash)
        # What is in memory is the file as it is now. The stamps it had
        # before are kept for undo, which puts back the older contents.
        self.old_stamps = {p: self.model.disk_stamps.get(p) for p in reloaded}
        for layer_path in reloaded:
            self.model.stamp_layer_file(layer_path)
        self.was_unsaved = [p for p in reloaded
                            if p in self.model.effected_layers]
        for layer_path in self.was_unsaved:
            # What is in memory is what is on disk again, so whatever was
            # unsaved about it is gone rather than still pending.
            self.model.effected_layers.remove(layer_path)
        self._settle(reloaded, was_stacked)
        if len(self.layer_paths) == 1 and self.layer_paths[0] in reloaded:
            aliases = self.model.get_layer_alias(self.layer_paths[0])
        else:
            aliases = '{} layers'.format(len(self.layer_paths))
        self.setText('Reloaded {}'.format(aliases))

    @processing
    def undo(self):
        if not self.stash:
            return
        was_stacked = self._stack()
        layers = [l for l in self.stage._sub_layers
                  if l.real_path in self.stash]
        self.stage.reload_layers(layers, source=self.stash)
        for layer_path in self.was_unsaved:
            self.model.effected_layers.add(layer_path)
        for layer_path, stamp in self.old_stamps.items():
            if stamp is None:
                self.model.disk_stamps.pop(layer_path, None)
            else:
                self.model.disk_stamps[layer_path] = stamp
        self._settle(list(self.stash), was_stacked)


class SetLayerReferences(NxtCommand):
    """Replace the whole list of references a layer holds.

    References are stored as written, so the list is strings, not layers:
    a partial path stays partial and keeps resolving through roots the way
    it did before. Nothing is written to disk here. This marks the layer
    unsaved like any other edit, and saving the layer writes it.
    """

    def __init__(self, layer_path, references, model):
        """
        :param layer_path: real path of the layer being edited
        :type layer_path: str
        :param references: the references it should hold, in order, as
            they are to be stored
        :type references: list
        """
        super(SetLayerReferences, self).__init__(model)
        self.model = model
        self.stage = model.stage
        self.layer_path = layer_path
        self.new_references = list(references)
        layer = model.lookup_layer(layer_path)
        self.old_references = list(layer.get_references()) if layer else []

    def changed(self):
        """Whether this would do anything at all.

        Order counts: references are a stack, so moving one is a change
        even though the set is the same.
        """
        return self.new_references != self.old_references

    def _apply(self, references):
        """Put the layer's references where the list says.

        :return: real paths of the layers taken out of the stage
        :rtype: list
        """
        layer = self.model.lookup_layer(self.layer_path)
        if layer is None:
            logger.error('Cannot set references, no layer at %s'
                         % self.layer_path)
            return []
        # Recorded on the command, so a throw partway through still leaves
        # the caller able to say which layers went.
        removed = self._removed = []
        # Take the existing referenced layers out of the stage first. The
        # ones still wanted come back below, reloaded, which is what makes
        # a changed reference actually show up.
        for ref_data in list(layer.sub_layers):
            ref_layer = ref_data.get('layer')
            if ref_layer is not None:
                removed.append(ref_layer.real_path)
                self.stage.remove_sublayer(ref_layer)
        layer.sub_layers = []
        layer.sub_layer_paths = []
        layer_dir = ''
        if layer.real_path:
            layer_dir = os.path.dirname(layer.real_path)
        insert_idx = layer.layer_idx() + 1
        # new_sublayer puts each one at the front of the parent's list, so
        # adding backwards is what leaves them in the order asked for.
        for reference in reversed(references):
            real_path, found = nxt_io.expand_reference_path(reference,
                                                            layer_dir)
            if not found:
                # Keep it. A reference to something not on this machine is
                # still the graph's intent, and dropping it silently would
                # be worse than a layer that does not load.
                layer.sub_layer_paths.insert(0, reference)
                layer.sub_layers.insert(0, {SAVE_KEY.FILEPATH: reference})
                logger.warning('Reference "%s" from %s was not found'
                               % (reference, layer.alias))
                continue
            layer_data = nxt_io.load_file_data(real_path)
            layer_data.update({'parent_layer': layer,
                               SAVE_KEY.FILEPATH: reference,
                               SAVE_KEY.REAL_PATH: real_path,
                               'alias': layer_data.get('name')})
            self.stage.new_sublayer(layer_data=layer_data, idx=insert_idx)
        return removed

    def _target_path(self):
        """Where the target layer is, before we start moving layers about."""
        target = self.model.target_layer
        return getattr(target, 'real_path', None)

    def _display_path(self):
        """Which layer the graph is being looked at through.

        The comp is built from this one, so it matters more than the
        target: left pointing at a layer that is gone, the graph on screen
        is composited from the wrong place in the stack and keeps showing
        nodes from layers that are no longer loaded.
        """
        display = self.model.display_layer
        return getattr(display, 'real_path', None)

    def _settle(self, removed, was_targeting, was_displaying=None):
        """Put the model back on its feet after layers have come and gone.

        Applying rebuilds every referenced layer, including the ones that
        are staying, because that is what makes the result identical to
        opening a file that declares these references. The cost is that a
        layer which is still there is not the same object it was, and the
        model holds layer objects: the target is one. Left alone it points
        at a layer that is not in the stage, and everything reaching for
        the target then works on a layer outside the graph, which in a DCC
        takes the application down rather than raising.

        So the target is restored by path. It survives if its layer is
        still referenced, whether or not it was rebuilt, and only falls
        back to the top when the layer it named has really gone.

        The layer manager rebuilds on layer_removed, and has to be told
        about every layer that went, not only the ones that came.
        """
        # Which layers exist has changed, so say so before anything else.
        # The layer tree rebuilds on these and lets go of the indices it
        # was holding; everything below can make a view repaint, and a
        # repaint against the old shape reaches for layers that are gone.
        for real_path in removed:
            self.model.layer_removed.emit(real_path)
        self.model.layer_added.emit(self.layer_path)
        # Rebuild through the display layer rather than through the comp.
        # update_comp_layer builds from the comp's own index, and once
        # layers have come and gone that index points somewhere else in
        # the stack, so the graph gets composited from the wrong place and
        # keeps nodes belonging to layers that are no longer loaded.
        # Everything downstream, the build view included, reads that comp.
        display = None
        if was_displaying:
            display = self.model.lookup_layer(was_displaying)
        self.model.set_display_layer(display or self.stage.top_layer)
        if was_targeting and self.model.lookup_layer(was_targeting):
            self.model.set_target_layer(was_targeting)
        else:
            self.model.set_target_layer(LAYERS.TOP)

    def _apply_and_settle(self, references):
        """Apply the references, and settle the model whatever happens.

        Applying takes every referenced layer out before putting the
        wanted ones back, so a throw halfway leaves the stage holding
        neither: the layers gone from the stack, and a comp still full of
        their nodes because the rebuild never ran. One unreadable file
        nested under a reference used to do exactly that to the whole
        graph.

        Whatever came back is what there is. Settling is about making the
        model agree with the stage, and it has to happen even when
        applying went badly, so what is on screen is what is loaded.
        """
        was_targeting = self._target_path()
        was_displaying = self._display_path()
        self._removed = []
        try:
            self._apply(references)
        finally:
            self._settle(self._removed, was_targeting, was_displaying)

    @processing
    def redo(self):
        if not self.changed():
            # Nothing to do, and saying so beats a recomp that changes
            # nothing.
            self.setText('References unchanged on {}'.format(self.layer_path))
            return
        self.redo_effected_layer(self.layer_path)
        self._apply_and_settle(self.new_references)
        self.setText('Set references on {}'.format(self.layer_path))

    @processing
    def undo(self):
        if not self.changed():
            return
        self.undo_effected_layer(self.layer_path)
        self._apply_and_settle(self.old_references)


class RemoveLayer(ReferenceLayer):
    """Remove existing layer"""
    def __init__(self, layer_path, model):
        idx = model.lookup_layer(layer_path).layer_idx()
        super(RemoveLayer, self).__init__(layer_path, idx, model, None)
        self.text = "Removed reference to {}".format(layer_path)

    @processing
    def undo(self):
        super(RemoveLayer, self).redo()
        self.setText(self.text)

    @processing
    def redo(self):
        super(RemoveLayer, self).undo()
        self.setText(self.text)


class MuteToggleLayer(NxtCommand):

    """Toggles muting an existing layer"""

    def __init__(self, layer_path, model):
        super(MuteToggleLayer, self).__init__(model)
        self.layer_path = layer_path
        self.model = model
        self.layer_paths = []

    def undo(self):
        self.toggle_state()
        for layer_path in self.layer_paths:
            self.undo_effected_layer(layer_path)

    def redo(self):
        self.layer_paths = []
        self.toggle_state()
        for layer_path in self.layer_paths:
            self.redo_effected_layer(layer_path)

    @processing
    def toggle_state(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            state = not layer.get_muted(local=True)
            layer.set_muted(state)
            self.layer_paths.append(layer.real_path)
        else:
            state = not layer.get_muted(local=False)
            self.model.top_layer.set_mute_over(layer.filepath, state)
            self.layer_paths.append(self.model.top_layer.real_path)
        self.model.update_comp_layer(rebuild=True)
        self.model.layer_mute_changed.emit((self.layer_path,))
        self.setText("Toggle {} muted.".format(layer.get_alias()))


class SoloToggleLayer(NxtCommand):

    """Toggles soloing an existing layer"""

    def __init__(self, layer_path, model):
        super(SoloToggleLayer, self).__init__(model)
        self.layer_path = layer_path
        self.model = model
        self.layer_paths = []

    def undo(self):
        self.toggle_state()
        for layer_path in self.layer_paths:
            self.undo_effected_layer(layer_path)

    def redo(self):
        self.layer_paths = []
        self.toggle_state()
        for layer_path in self.layer_paths:
            self.redo_effected_layer(layer_path)

    @processing
    def toggle_state(self):
        layer = self.model.lookup_layer(self.layer_path)

        if layer is self.model.top_layer:
            state = not layer.get_soloed(local=True)
            layer.set_soloed(state)
            self.layer_paths.append(layer.real_path)
        else:
            state = not layer.get_soloed(local=False)
            self.model.top_layer.set_solo_over(layer.filepath, state)
            self.layer_paths.append(self.model.top_layer.real_path)
        self.model.update_comp_layer(rebuild=True)
        self.model.layer_solo_changed.emit((self.layer_path,))
        self.setText("Toggle {} soloed.".format(layer.get_alias()))


class SetLayerColor(NxtCommand):
    changes_comp = False
    def __init__(self, color, layer_path, model):
        """Sets the color for a given layer, if the layer is not a top layer
        the top layer store an overrides.
        :param color: string of new layer alias (name)
        :param layer_path: real path of layer
        :param model: StageModel
        """
        super(SetLayerColor, self).__init__(model)
        self.layer_path = layer_path
        self.color = color
        self.old_color = ''
        self.model = model
        self.stage = model.stage

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            layer.color = self.old_color
        else:
            layer.set_color_over(self.old_color)
        self.undo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_color_changed.emit(self.layer_path)

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            self.old_color = layer.get_color(local=True)
            layer.color = self.color
        else:
            self.old_color = layer.get_color(fallback_to_local=False)
            layer.set_color_over(self.color)
        self.redo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_color_changed.emit(self.layer_path)
        self.setText("Set {} color to {}".format(layer.filepath, self.color))


class SetLayerLock(NxtCommand):
    changes_comp = False
    def __init__(self, lock, layer_path, model):
        """Sets the color for a given layer, if the layer is not a top layer
        the top layer store an overrides.
        :param lock: bool of the desired lock state, if None is passed its
        considered a revert.
        :param layer_path: real path of layer
        :param model: StageModel
        """
        super(SetLayerLock, self).__init__(model)
        self.layer_path = layer_path
        self.lock = lock
        self.old_lock = None
        self.model = model
        self.stage = model.stage
        self.prev_target_layer_path = None

    @processing
    def undo(self):
        layer = self.model.lookup_layer(self.layer_path)
        if layer is self.model.top_layer:
            layer.lock = self.old_lock
        else:
            layer.set_locked_over(self.old_lock)
        self.undo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_lock_changed.emit(self.layer_path)
        if self.prev_target_layer_path:
            prev_tgt = self.model.lookup_layer(self.prev_target_layer_path)
            if prev_tgt != self.model.target_layer:
                self.model._set_target_layer(prev_tgt)

    @processing
    def redo(self):
        layer = self.model.lookup_layer(self.layer_path)
        self.prev_target_layer_path = self.model.get_layer_path(self.model.target_layer, LAYERS.TARGET)
        self.old_lock = layer.get_locked(fallback_to_local=False)
        layer.set_locked_over(self.lock)
        self.redo_effected_layer(self.model.top_layer.real_path)
        self.model.layer_lock_changed.emit(self.layer_path)
        move_tgt = layer == self.model.target_layer
        if move_tgt:
            self.model._set_target_layer(self.model.top_layer)
            logger.warning('You locked your target layer, setting target layer to TOP layer.')
            self.model.request_ding.emit()
        self.setText("Set {} lock to {}".format(layer.filepath, self.lock))


def _add_node_hierarchy(base_node_path, model, layer):
    stage = model.stage
    comp_layer = model.comp_layer
    new_node_paths = []
    new_nodes = []
    node_hierarchy = nxt_path.str_path_to_node_namespace(base_node_path)
    new_node_table, dirty = stage.add_node_hierarchy(node_hierarchy,
                                                     parent=None, layer=layer,
                                                     comp_layer=comp_layer)

    for nn_p, n in new_node_table:
        display_node = comp_layer.lookup(nn_p)
        if display_node is not None:
            display_child_order = getattr(display_node,
                                          INTERNAL_ATTRS.CHILD_ORDER)
            old_child_order = getattr(n, INTERNAL_ATTRS.CHILD_ORDER)
            new_child_order = list_merger(display_child_order,
                                          old_child_order)
            setattr(n, INTERNAL_ATTRS.CHILD_ORDER, new_child_order)
        new_node_paths += [nn_p]
        new_nodes += [n]
    return new_nodes, new_node_paths, dirty


def undo_debug(cmd, start):
    update_time = str(int(round((time.time() - start) * 1000)))
    logger.debug("Undo " + cmd.text() + " | " + update_time + "ms")


def redo_debug(cmd, start):
    update_time = str(int(round((time.time() - start) * 1000)))
    logger.debug(cmd.text() + " | " + update_time + "ms")
