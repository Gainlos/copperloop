# Public one-pole search participant

The input is the certified SNS07 development PCB and the public extension contract. The participant reads no candidate boards, simulator results or grading code. It does not call a model, run KiCad or perform a simulator trial during search. The caller verifies the proposed files independently.

## Electrical search

For each listed R, compute shared-source DC attenuation with both branches connected, including the probe-short case. Reject R values violating either DC gain or fault current. At zero source resistance the branches decouple. For each such process and load case, the ideal periodic ripple is Vdc × tanh(1/(4 f τ)), and the allowed residual fraction is exp(−22 ms/τ) ≤ 0.05. Here τ is the parallel combination of actual R and load times actual C. Intersect these necessary bounds on nominal C and inspect only listed capacitors in that interval.

Eliminate the common PWM drive node to form a two-node linear RC system. Diagonalize the symmetric conductance matrix scaled by the square roots of the capacitances. Evaluate shared-source DC, the step residual at both deadlines, and the periodic transition-to-transition voltage differences in nine public cases. The passive step response is monotone. Treat switching-edge ripple as a planning estimate. A separate simulator still needs to check time-domain extrema and settling.

Discard cases violating the original branch limits. For MON rank by the maximum fraction consumed across permitted DC attenuation, deadline residual, peak-to-peak ripple and fault current. The smallest fraction wins with catalogue order breaking exact ties. The model includes one added R and one added C. It does not optimize arbitrary networks or certify arbitrary process combinations.

## Placement and wiring

Extract PWM front-copper segment endpoints, old filled ground polygons, the two footprint pad pitches, via and trace obstacles, pad extents and approximate front text extents. Search a straight R, probe, C row with a vertical PWM lead. Try increasing lead lengths from 2 mm in 0.5 mm steps, then sorted tap coordinates, negative before positive y offsets, and left before right. Use a 4.5 mm pitch to leave space for the reference labels. Require the complete front row envelope to lie within existing ground fill and reject conflict with existing geometry. The return relies on a fresh ground fill. The schema checks bounds, segment limits and total length.

The trial budget charges one unit per R domain, one per surviving RC pair evaluated across nine cases and one per row and escape attempt. Algebraic pruning within a domain and board parsing incur no extra units. On the certified development board 17 + 12 + 19 = 48 units produced a proposal. With budget 47 that proposal is unavailable. This count measures search work, not wall time or independent grading cost.

The approach does not route around obstacles, introduce vias or optimize wire length globally. Its approximate occupancy envelopes and old ground mask may reject usable areas and cannot guarantee return connectivity after refill. Full ERC, DRC, parity and transient checks remain independent.
