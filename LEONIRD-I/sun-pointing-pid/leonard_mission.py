# leonard mission: 1U cubesat with 5 magnetorquers and no reaction wheels
# this is the file i run
#
# the mission goes: wait switched off -> detumble -> point (at the sun so we can charge)
#
# other files:
#   settings.py            all the numbers
#   leonard_controller.py  decides how strong each coil should be
#   solar_power.py         solar panel power and battery
#   report.py              prints the results and makes the graphs
#
# based on the GenADCS tutorials (deployment wait, B-dot detumbling, magnetorquer pointing)
from datetime import datetime
import numpy as np
import ADCS
from ADCS.satellite_hardware.disturbances import (GeometryFace, GeometryConfig, GG_Disturbance,
                                                  Drag_Disturbance, SRP_Disturbance, Dipole_Disturbance)
from ADCS.satellite_factory.sensors import create_bmx055_magnetometers   # a real magnetometer part

import settings
import report
from leonard_controller import MissionController

# ======== 1. build the satellite ========
# unit arrows along the satellite's own axes
x = np.array([1.0, 0.0, 0.0])
y = np.array([0.0, 1.0, 0.0])
z = np.array([0.0, 0.0, 1.0])

# one coil on every face except the top. a coil points straight out of its face
# ADCS calls the limit "max_torque" but for a magnetorquer it's really the max dipole
plus_x_coil = ADCS.MTQ(axis=x, max_torque=settings.coil_max_dipole)      # +x face
minus_x_coil = ADCS.MTQ(axis=-x, max_torque=settings.coil_max_dipole)    # -x face
plus_y_coil = ADCS.MTQ(axis=y, max_torque=settings.coil_max_dipole)      # +y face
minus_y_coil = ADCS.MTQ(axis=-y, max_torque=settings.coil_max_dipole)    # -y face
minus_z_coil = ADCS.MTQ(axis=-z, max_torque=settings.coil_max_dipole)    # bottom face

# the order matters, the controller gives its commands back in this same order
all_coils = [plus_x_coil, minus_x_coil, plus_y_coil, minus_y_coil, minus_z_coil]

# magnetometer (measures earth's magnetic field), comes with realistic noise
all_sensors = create_bmx055_magnetometers()

# the 6 faces of the cube, needed for air drag and sunlight pressure
faces = []
for normal in [x, -x, y, -y, z, -z]:
    face = GeometryFace(area=settings.side_length ** 2,           # m^2
                        centroid=normal * settings.side_length / 2,   # middle of the face
                        normal=normal,                            # which way the face points
                        eta_s=0.5, eta_d=0.2, eta_a=0.3,          # how light bounces off / gets absorbed
                        CD=2.2)                                   # drag coefficient
    faces.append(face)
geometry = GeometryConfig(faces)

# the small outside pushes on a real satellite
disturbances = [GG_Disturbance(),                       # gravity pulling a bit unevenly
                Drag_Disturbance(geometry),             # the very thin air
                SRP_Disturbance(geometry),              # sunlight pushing on it
                Dipole_Disturbance(np.array(settings.residual_dipole))]   # our leftover magnetism

# which side we're steering: the panels (-z) when charging, otherwise the antenna (+z)
if settings.pointing_target == 'sun':
    pointed_face = -z
else:
    pointed_face = z

inertia_matrix = np.diag(settings.inertia)              # 3x3 matrix with the inertia on the diagonal

satellite = ADCS.Satellite(mass=settings.satellite_mass,
                           J_0=inertia_matrix,
                           actuators=all_coils,
                           sensors=all_sensors,
                           disturbances=disturbances,
                           boresight=pointed_face)

# ======== 2. orbit and starting spin ========
# the simulator counts time in centuries since noon on jan 1 2000
seconds_since_2000 = (settings.start_date - datetime(2000, 1, 1, 12)).total_seconds()
start_time = seconds_since_2000 / (36525 * 86400)

if settings.iss_tle_line1 is None:
    orbit = ADCS.Orbital_State.from_keplerian(J2000=start_time,
                                              a=6378.137 + settings.iss_altitude,   # km from earth's center
                                              e=settings.iss_eccentricity,
                                              i=settings.iss_inclination,
                                              raan=settings.iss_raan,
                                              arg_periapsis=settings.iss_arg_perigee,
                                              true_anomaly=settings.iss_true_anomaly,
                                              ephem=ADCS.Ephemeris())
else:
    orbit = ADCS.Orbital_State.from_TLE(settings.iss_tle_line1, settings.iss_tle_line2, J2000=start_time)

# make the spin axis length 1, then multiply by how fast we spin
spin_axis = np.array(settings.tumble_direction) / np.linalg.norm(settings.tumble_direction)

starting_state = ADCS.State(w=np.radians(settings.tumble_rate) * spin_axis,   # spin rate (rad/s)
                            q=np.array([1.0, 0.0, 0.0, 0.0]),                 # starting orientation
                            h=np.zeros(0))                                    # no reaction wheels

# ======== 3. wait after deployment ========
# no controller here so the coils do nothing, it just keeps tumbling
wait_results = ADCS.simulate(x=starting_state, satellite=satellite, os0=orbit,
                             dt=10.0, tf=settings.deployment_wait)
wait_run = wait_results.first()
state_after_wait = wait_run.state_hist[-1]              # last state of the wait
orbit_after_wait = wait_run.os_hist[-1]                 # where we are at the end of the wait

# ======== 4. what to point at ========
if settings.pointing_target == 'sun':
    goal = ADCS.goals.Sun_Goal()
elif settings.pointing_target == 'tangential':
    goal = ADCS.goals.LVLH_Tangential_Goal()
elif settings.pointing_target == 'station':
    goal = ADCS.goals.Coordinate_Goal(lat=settings.station_latitude,
                                      lon=settings.station_longitude,
                                      alt=settings.station_altitude)
else:
    goal = ADCS.goals.Nadir_Goal()

# ======== 5. detumble then point ========
controller = MissionController(satellite)

results = ADCS.simulate(x=state_after_wait,             # carry on from where the wait ended
                        satellite=satellite,
                        os0=orbit_after_wait,
                        controller=controller,
                        goal=goal,
                        dt=settings.time_step,
                        tf=settings.end_time)

# ======== 6. results ========
summary = report.analyse_results(wait_results, results, controller.mode_history)
report.print_summary(summary, orbit)
report.make_plots(summary)
