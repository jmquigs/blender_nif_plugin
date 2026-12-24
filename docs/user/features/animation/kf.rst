Keyframe files (.kf)
====================
.. _user-features-animation-kf:

Animation sequences for armatures, such as idle animations, can be imported and
exported for Oblivion, Fallout 3 (and New Vegas) and Civilization IV.

Import
------

#. Import the skeleton (for example ``skeleton.nif``) first.
#. If there is more than one armature in the scene, select the right one.
#. Use :menuselection:`File --> Import --> NetImmerse/Gamebryo (.kf)`, with the same scale correction as for the skeleton.
   Several files can be selected.

* Each sequence becomes a new action, named after the sequence. The last one is made active.
* Text keys (``start``, ``end``, ``Sound: ...``) become pose markers of the action.
  Turn on :menuselection:`Marker --> Show Pose Markers` in the action editor to see and edit them.
* Compressed (B-spline) curves get a key on every frame.
* The priority of each bone is stored as Bone Priority in the bone properties. The bone has only one priority, so it is
  that of the last imported file.
* Animation of nodes which are not in the armature, and of anything but position, rotation and scale, is skipped with a
  warning.

Export
------

Make the action active and use :menuselection:`File --> Export --> NetImmerse/Gamebryo (.kf)`.

* The sequence gets the name of the action, without a number such as ``.001`` at the end.
* For Oblivion and Fallout 3, the name of a special idle must start with ``SpecialIdle_``. An action imported from a
  locomotion idle such as ``mtidle.kf`` is named ``Idle``; used as a special idle under that name, it can make the
  character fall through the ground. The exporter warns if the action is named ``Idle``, or is saved in an ``idleanims``
  folder without a ``SpecialIdle_`` name. The file is still written. Turn off Check Sequence Name to hide the warning,
  for example when replacing ``mtidle.kf`` itself.
* To set how often a special idle loops in the GECK, it needs pose markers named ``StartLoop`` and ``EndLoop``. Put them
  on other frames than ``start`` and ``end``, for example one frame after and before.
* Only pose markers are exported, not the markers of the scene. New markers are scene markers unless Show Pose Markers
  is on. To convert them, turn that off, select the markers and use :menuselection:`Marker --> Make Markers Local`, in
  the Action Editor mode of the dope sheet.
* The exporter warns about both of these. Turn off Check Markers to hide the warnings.
* Only bones with keys in the action are exported. Constraints (such as IK) are not: bake the action first.
* The first frame of the action, including its pose markers, becomes time 0.
* If the curves are not linear, a key is exported for every frame.
* ``start`` and ``end`` text keys are added if there are no such pose markers.
* The animation loops if a curve has a Cycles modifier, unless the Cycle Type setting says otherwise.
* Curves are not compressed again, so files can be larger than the original.
