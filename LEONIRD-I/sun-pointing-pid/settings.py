# all the numbers for the mission are here so i only have to change them in one place
# [PLACEHOLDER] means i guessed it and still need the real LEONIRD value
from datetime import datetime

# ---- what the satellite should point at ----
# 'sun'        : the solar panels (-z side) face the sun to charge
# 'tangential' : the antenna (+z) points the way we're travelling
# 'nadir'      : the antenna (+z) points straight down at earth
# 'station'    : the antenna (+z) follows the ground station (hard to do with only magnetorquers)
pointing_target = 'sun'

end_time = 20000.0                  # s, how long to simulate after the ADCS turns on (about 3.6 orbits)
time_step = 5.0                     # s, how often the controller runs

# ---- the satellite (1U) ----
satellite_mass = 1.33               # kg                                          [PLACEHOLDER]
side_length = 0.1                   # m, length of one side of the cube
inertia = [0.0024, 0.0022, 0.0020]  # kg*m^2, how hard it is to spin around x, y, z  [PLACEHOLDER]
residual_dipole = [0.001, -0.001, 0.002]   # A*m^2, leftover magnetism from wires and batteries [PLACEHOLDER]

# ---- magnetorquers (5 identical coils, fixed in the body) ----
coil_max_dipole = 0.05              # A*m^2, the strongest one coil can be        [PLACEHOLDER]
coil_power_at_max_dipole = 0.5      # W, power one coil uses at full strength     [PLACEHOLDER]
electronics_power = 0.0             # W, power the ADCS electronics always use    [PLACEHOLDER]

# ---- orbit (we get released from the ISS) ----
iss_altitude = 420.0                # km above earth
iss_eccentricity = 0.0005           # how oval the orbit is, 0 = perfect circle
iss_inclination = 51.64             # deg, tilt of the orbit from the equator
iss_raan = 0.0                      # deg, where the orbit crosses the equator going north [PLACEHOLDER]
iss_arg_perigee = 0.0               # deg, where the lowest point of the orbit is  [PLACEHOLDER]
iss_true_anomaly = 0.0              # deg, where on the orbit we start             [PLACEHOLDER]
start_date = datetime(2026, 11, 25, 12, 0, 0)   # when we get deployed, UTC        [PLACEHOLDER]
iss_tle_line1 = None                # paste a current ISS TLE here to use it instead of the numbers above
iss_tle_line2 = None

# ---- right after deployment ----
tumble_rate = 3.0                   # deg/s, how fast we're spinning when released
tumble_direction = [1.0, -0.7, 0.5] # the axis we're spinning around
deployment_wait = 3600.0            # s, we have to stay switched off this long

# ---- ground station (only used when pointing_target = 'station') ----
station_latitude = 42.3604          # deg
station_longitude = -71.09          # deg
station_altitude = 400              # km above sea level. check this: MIT is only about 0.01 km

# ---- detumbling (B-dot) ----
bdot_gain = 1e4                     # how hard B-dot brakes the spin
detumble_done_rate = 0.5            # deg/s, slower than this counts as detumbled
restart_factor = 6.0                # go back to detumbling if the spin passes 6 x detumble_done_rate

# ---- pointing (PID) ----
# P (proportional) is the spring, I (integral) is the memory, D (derivative) is the damper
# the three gains get worked out from these three times (see leonard_controller.py)
convergence_time = 30.0             # s, for P. smaller = stiffer spring
integral_time = 5000.0              # s, for I. bigger = gentler memory
spin_damping_time = 15.0            # s, for D. smaller = stronger damper
ramp_time = 300.0                   # s, the spring slowly gets to full strength over this long
max_error_angle = 60.0              # deg, the spring never pushes harder than it would at this error
integral_zone_angle = 30.0          # deg, the integral only adds up when we're this close to the target
integral_torque_limit = 2e-7        # N*m, the most torque the integral is allowed to ask for
roll_damping_fraction = 0.1         # how much to brake spin around the pointing side (1 = fully)
roll_priority = 0.3                 # how much roll matters when the coils can't do everything (1 = same as pointing)

# ---- solar panels and battery (we haven't picked parts yet so these are all fillers) ----
panels_open_after_detumble = True   # panels fold out when pointing first starts
panel_efficiency = 0.28             # fraction of sunlight turned into electricity    [PLACEHOLDER]
cell_coverage = 0.8                 # fraction of each panel covered by solar cells   [PLACEHOLDER]
battery_capacity = 10.0             # Wh, energy in a full battery                    [PLACEHOLDER]
battery_start = 0.5                 # 0.5 = battery starts half full                  [PLACEHOLDER]
charge_efficiency = 0.9             # fraction of panel power that makes it into the battery [PLACEHOLDER]
max_charge_power = 5.0              # W, fastest the battery is allowed to charge     [PLACEHOLDER]
other_loads_power = 0.5             # W, computer, radio and everything else          [PLACEHOLDER]

# ---- what counts as passing ----
max_detumble_minutes = 60.0         # detumbled within this many minutes
required_within_degrees = 30.0      # pointing has to be within this angle...
required_fraction = 0.80            # ...at least this fraction of the time
