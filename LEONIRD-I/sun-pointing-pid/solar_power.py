# solar panels and battery
# at every time step: are we in sunlight? how directly does each panel face the sun? how many watts?
import numpy as np
from ADCS.helpers.math_helpers import rot_mat

import settings

sunlight_strength = 1361.0          # W/m^2, how strong sunlight is above the atmosphere
panel_names = ['+x', '-x', '+y', '-y', '-z']

# which way each panel faces, in the satellite's own x, y, z
# folded: each panel is flat on its own face
folded_normals = np.array([[1, 0, 0],
                           [-1, 0, 0],
                           [0, 1, 0],
                           [0, -1, 0],
                           [0, 0, -1]])
# opened: the side panels hinge down from the bottom edge, so all 5 end up facing -z
open_normals = np.array([[0, 0, -1]] * 5)


def panel_power(states, orbit_states, panels_open):
    # gives back the watts from each panel at each step, and whether each step is in sunlight
    num_steps = len(panels_open)
    power = np.zeros((num_steps, 5))
    sunlit = np.zeros(num_steps, dtype=bool)

    # what one panel makes when it faces the sun head on
    full_power = sunlight_strength * settings.side_length ** 2 * settings.cell_coverage * settings.panel_efficiency

    for step in range(num_steps):
        orbit = orbit_states[step]
        sunlit[step] = orbit.is_sunlit()
        if not sunlit[step]:
            continue                                    # in earth's shadow so no power

        # arrow from us to the sun, then turned into the satellite's own x, y, z
        to_sun = orbit.get_sun_eci() - orbit.R
        to_sun = to_sun / np.linalg.norm(to_sun)
        to_sun_body = rot_mat(states[step, 3:7]).T @ to_sun

        if panels_open[step]:
            normals = open_normals
        else:
            normals = folded_normals

        # 1 = facing the sun head on, 0 = edge on or facing away
        facing = np.clip(normals @ to_sun_body, 0, None)
        power[step] = full_power * facing

    return power, sunlit


def battery_history(generated_power, used_power):
    # gives back the watts going into the battery and how full it is (0 to 1) at every step
    # what's left after running the satellite, but never faster than the battery can take
    net_power = np.minimum(settings.charge_efficiency * generated_power - used_power, settings.max_charge_power)

    battery_level = np.zeros(len(net_power))
    energy = settings.battery_start * settings.battery_capacity         # Wh in the battery right now
    for step in range(len(net_power)):
        energy = energy + net_power[step] * settings.time_step / 3600
        energy = min(max(energy, 0.0), settings.battery_capacity)       # can't go below empty or above full
        battery_level[step] = energy / settings.battery_capacity

    return net_power, battery_level
