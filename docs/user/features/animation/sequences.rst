Animation Sequences in Nif Files
================================
.. _animation-sequences:

Some nif files contain animation sequences, such as the ``Open`` and ``Close`` sequences of a Fallout 3 door or
container. The game plays them by name, for instance when a switch is used.

These sequences are kept for export, but are not converted to Blender animation:

* Import stores the sequences, the controllers they use, and the particle systems of the nif in the top-level objects.
  This does not depend on the Animation import setting. The original nif is not needed after import.

* Export adds them to the new nif if Process is set to All (nif). They are left out with Geometry only.

* They only work with nifs imported by a version of the plugin with this feature. Import older ones again.

Things to look out for:

* Do not delete the top-level object of the nif (for Fallout 3 usually the one named ``... NonAccum``); it holds the data.

* The sequences refer to objects by name. If you rename or delete an animated object, its animation is left out, with a
  warning. A particle system is left out if an object it needs, such as its emitter, is missing.

* The root block gets the name it had in the imported nif, instead of the name of the file.

* If you move an animated object, it still plays its animation at the original position. Export warns about this.
  Edit the mesh instead.

* The stored animation replaces Blender animation of the same type on the same object.

* Vertex morphs in a sequence are not supported, and are left out with a warning.
