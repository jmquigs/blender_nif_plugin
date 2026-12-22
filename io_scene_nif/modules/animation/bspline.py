# ***** BEGIN LICENSE BLOCK *****
#
# Copyright © 2005-2015, NIF File Format Library and Tools contributors.
# All rights reserved.
#
# Redistribution and use in source and binary forms, with or without
# modification, are permitted provided that the following conditions
# are met:
#
#    * Redistributions of source code must retain the above copyright
#      notice, this list of conditions and the following disclaimer.
#
#    * Redistributions in binary form must reproduce the above
#      copyright notice, this list of conditions and the following
#      disclaimer in the documentation and/or other materials provided
#      with the distribution.
#
#    * Neither the name of the NIF File Format Library and Tools
#      project nor the names of its contributors may be used to endorse
#      or promote products derived from this software without specific
#      prior written permission.
#
# THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
# "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES, INCLUDING, BUT NOT
# LIMITED TO, THE IMPLIED WARRANTIES OF MERCHANTABILITY AND FITNESS
# FOR A PARTICULAR PURPOSE ARE DISCLAIMED. IN NO EVENT SHALL THE
# COPYRIGHT OWNER OR CONTRIBUTORS BE LIABLE FOR ANY DIRECT, INDIRECT,
# INCIDENTAL, SPECIAL, EXEMPLARY, OR CONSEQUENTIAL DAMAGES (INCLUDING,
# BUT NOT LIMITED TO, PROCUREMENT OF SUBSTITUTE GOODS OR SERVICES;
# LOSS OF USE, DATA, OR PROFITS; OR BUSINESS INTERRUPTION) HOWEVER
# CAUSED AND ON ANY THEORY OF LIABILITY, WHETHER IN CONTRACT, STRICT
# LIABILITY, OR TORT (INCLUDING NEGLIGENCE OR OTHERWISE) ARISING IN
# ANY WAY OUT OF THE USE OF THIS SOFTWARE, EVEN IF ADVISED OF THE
# POSSIBILITY OF SUCH DAMAGE.
#
# ***** END LICENSE BLOCK *****
"""Evaluation of the B-spline curves of Gamebryo's compressed animations.

These are open uniform B-splines of degree 3: the curve starts at the first
control point and ends at the last one, but does not go through the others.
"""

DEGREE = 3


def get_sample_times(start_time, stop_time, fps):
    """Get the times of all whole frames from start to stop (included)."""
    first = round(start_time * fps)
    last = max(round(stop_time * fps), first)
    return [frame / fps for frame in range(first, last + 1)]


def evaluate(points, position):
    """Get the point of the curve at the given position, from 0.0 (start of the
    curve) to 1.0 (end of the curve).

    :param points: The control points, a list of tuples.
    """
    degree = min(DEGREE, len(points) - 1)
    num_spans = len(points) - degree
    u = min(max(position, 0.0), 1.0) * num_spans
    span = min(int(u), num_spans - 1)

    def knot(i):
        return min(max(i - degree, 0), num_spans)

    # de Boor's algorithm
    result = [points[span + i] for i in range(degree + 1)]
    for level in range(1, degree + 1):
        for i in range(degree, level - 1, -1):
            left = knot(span + i)
            right = knot(span + i + 1 + degree - level)
            alpha = (u - left) / (right - left)
            result[i] = tuple((1.0 - alpha) * a + alpha * b for a, b in zip(result[i - 1], result[i]))
    return result[degree]


def sample(points, start_time, stop_time, times):
    """Get a list of (time, value) for the curve at the given times. The list
    is empty if there are no control points."""
    if not points:
        return []
    duration = stop_time - start_time
    return [(time, evaluate(points, (time - start_time) / duration if duration > 0 else 0.0))
            for time in times]
