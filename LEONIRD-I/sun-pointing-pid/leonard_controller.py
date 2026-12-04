# the controllers. every time step they decide how strong each coil should be
#   MissionController : picks the mode (detumble first, then pointing)
#   PIDController     : does the pointing math
import numpy as np
import ADCS
from ADCS.controller import Controller                      # the empty template every controller is built on
from ADCS.helpers.math_helpers import rot_mat               # quaternion -> 3x3 rotation matrix
from ADCS.satellite_hardware.sensors import MTM             # the magnetometer type, so we can find them
from ADCS.orbits.universal_constants import TimeConstants   # converts centuries to seconds

import settings


class PIDController(Controller):
    # PID = three pushes added together
    #   P (proportional) : a spring. pushes back harder the further we are from the target
    #   I (integral)     : a memory. adds up leftover error to cancel a small steady push
    #   D (derivative)   : a damper. slows the spin down

    # __init__ runs once at the start. anything saved as self.something can be used later
    def __init__(self, satellite_model):
        super().__init__(satellite_model)       # let the template do its own setup

        # ---- the three gains ----
        average_inertia = np.mean(settings.inertia)
        # damper strength: how hard to brake for each unit of spin error
        self.derivative_gain = average_inertia / settings.spin_damping_time
        # spring strength (the 2 is because the attitude error is about half the real angle)
        self.proportional_gain = 2 * self.derivative_gain / settings.convergence_time
        # memory strength: how fast the integral builds up
        self.integral_gain = self.proportional_gain / settings.integral_time

        # ---- limits ----
        # the attitude error is sin(angle / 2), so the angle limits get converted the same way
        self.max_attitude_error = np.sin(np.radians(settings.max_error_angle) / 2)
        self.integral_zone = np.sin(np.radians(settings.integral_zone_angle) / 2)
        self.integral_torque_limit = settings.integral_torque_limit
        self.roll_damping_fraction = settings.roll_damping_fraction
        self.roll_priority = settings.roll_priority

        # ---- coils ----
        # coil_matrix: rows are x, y, z and each column is the direction one coil points
        #            +x  -x  +y  -y  -z
        #        x [  1  -1   0   0   0 ]
        #        y [  0   0   1  -1   0 ]
        #        z [  0   0   0   0  -1 ]
        self.coil_matrix = np.column_stack([coil.axis for coil in satellite_model.actuators])
        # strongest dipole each coil can make (the library calls it u_max)
        self.max_dipole_per_coil = np.array([coil.u_max for coil in satellite_model.actuators])

        # ---- magnetometer ----
        # turns the raw sensor readings into the magnetic field [Bx, By, Bz]
        self.magnetometer_matrix, _ = self.build_sensor_matrix_pinv(
            sensors=satellite_model.sensors, sensor_type=MTM)

        self.reset_integral()

    # empties the integral memory, done every time pointing starts
    def reset_integral(self):
        self.integral_torque = np.zeros(3)      # N*m, what the I term is asking for right now
        self.previous_time = None               # s, used to work out the time step

    # find_u runs every time step. ADCS needs these exact input names:
    #   x_hat   = current state (orientation and spin)
    #   sens    = raw sensor readings
    #   est_sat = the satellite model
    #   os_hat  = where we are in the orbit and what time it is
    #   goal    = what to point at
    # ramp goes from 0 to 1 so the spring starts gently
    def find_u(self, x_hat, sens, est_sat, os_hat, goal=None, ramp=1.0):

        # ---- read the current state ----
        current_quaternion = x_hat.q            # orientation as 4 numbers
        current_spin_rate = x_hat.w             # spin around its own x, y, z (rad/s)
        inertia_matrix = est_sat.J_0

        # the side of the satellite we're steering, made into length 1
        pointing_direction = est_sat.get_boresight(goal.boresight_name)
        pointing_direction = pointing_direction / np.linalg.norm(pointing_direction)

        # ---- step 1: attitude error ----
        # 3 numbers, all zero when we're exactly on target
        attitude_error = goal.error(q=current_quaternion,
                                    body_boresight=pointing_direction,
                                    os0=os_hat)
        error_size = np.linalg.norm(attitude_error)

        # ---- step 2: spin rate error ----
        # the target itself might be moving, so compare against how fast it moves
        _, target_spin_rate_star_frame = goal.to_ref(os0=os_hat)
        star_to_body = rot_mat(current_quaternion).T        # .T flips it to go from stars to satellite
        target_spin_rate = star_to_body @ target_spin_rate_star_frame
        spin_rate_error = current_spin_rate - target_spin_rate

        # ---- step 3: P term (spring) ----
        # if the error is huge, shrink it to the max so we never push too hard
        limited_error = attitude_error * min(1.0, self.max_attitude_error / max(error_size, 1e-12))
        spring_torque = -ramp * self.proportional_gain * limited_error

        # ---- step 4: I term (memory) ----
        self.update_integral(attitude_error, os_hat)

        # ---- step 5: D term (damper) ----
        # split the spin error into "roll" (around the side we're steering) and everything else
        # roll doesn't move where we point, so we only brake it a little
        roll_rate_error = np.dot(spin_rate_error, pointing_direction) * pointing_direction
        other_rate_error = spin_rate_error - roll_rate_error
        damper_torque = -self.derivative_gain * (other_rate_error
                                                 + self.roll_damping_fraction * roll_rate_error)

        # ---- step 6: total torque we want ----
        # the last part cancels the way a spinning body resists being turned
        gyroscopic_torque = np.cross(current_spin_rate, inertia_matrix @ current_spin_rate)
        desired_torque = spring_torque + self.integral_torque + damper_torque + gyroscopic_torque

        # ---- step 7: measure the magnetic field ----
        magnetic_field = self.magnetometer_matrix @ np.nan_to_num(sens)    # missing readings become 0

        # ---- step 8: turn the torque into coil commands ----
        return self.torque_to_coils(desired_torque, magnetic_field, pointing_direction)

    def update_integral(self, attitude_error, os_hat):
        now = os_hat.J2000 * TimeConstants.cent2sec             # current time in seconds
        close_to_target = np.linalg.norm(attitude_error) < self.integral_zone

        # only add to the memory when we're already close (called anti-windup)
        if self.previous_time is not None and close_to_target:
            time_step = now - self.previous_time
            self.integral_torque = self.integral_torque - self.integral_gain * attitude_error * time_step

            # don't let the memory get bigger than the limit
            integral_size = np.linalg.norm(self.integral_torque)
            if integral_size > self.integral_torque_limit:
                self.integral_torque = self.integral_torque * (self.integral_torque_limit / integral_size)

        self.previous_time = now

    def torque_to_coils(self, desired_torque, magnetic_field, pointing_direction):
        num_coils = len(self.max_dipole_per_coil)
        if np.dot(magnetic_field, magnetic_field) < 1e-20:      # no field = nothing to push against
            return np.zeros(num_coils)

        # coils can never push along the magnetic field, so part of the torque we want is impossible
        # we choose to give up mostly roll, so the pointing part stays accurate (this made the spikes much less common)
        field_direction = magnetic_field / np.linalg.norm(magnetic_field)
        weighted_direction = field_direction + (1 / self.roll_priority - 1) * np.dot(
            pointing_direction, field_direction) * pointing_direction
        possible_torque = desired_torque - weighted_direction * np.dot(field_direction, desired_torque) / np.dot(
            field_direction, weighted_direction)

        # torque = dipole x field, solved backwards for the dipole
        desired_dipole = np.cross(magnetic_field, possible_torque) / np.dot(magnetic_field, magnetic_field)

        # split the dipole between the 5 coils. pinv picks the split that uses the least power
        coil_commands = np.linalg.pinv(self.coil_matrix) @ desired_dipole

        # if any coil is over its limit, shrink all of them together so the direction stays the same
        biggest_fraction = np.max(np.abs(coil_commands) / self.max_dipole_per_coil)
        if biggest_fraction > 1:
            coil_commands = coil_commands / biggest_fraction

        return coil_commands                    # one dipole (A*m^2) per coil


class MissionController(Controller):
    # two modes:
    #   'detumble' : B-dot (comes with ADCS) stops the tumbling using only the magnetometer
    #   'pointing' : the PID controller above

    def __init__(self, satellite_model):
        super().__init__(satellite_model)

        self.bdot = ADCS.controller.BDot(est_sat=satellite_model, gain=settings.bdot_gain)
        self.pointing = PIDController(satellite_model)

        self.mode = 'detumble'                  # the mode we're in right now
        self.mode_history = []                  # the mode at every step, used for the results
        self.pointing_start_time = 0.0          # s, when pointing last started

    def find_u(self, x_hat, sens, est_sat, os_hat, goal=None):
        spin_rate_size = np.degrees(np.linalg.norm(x_hat.w))    # how fast we're spinning (deg/s)
        now = os_hat.J2000 * TimeConstants.cent2sec             # current time in seconds

        # B-dot compares this reading with the last one, so it has to be called every step
        bdot_commands = self.bdot.find_u(x_hat=x_hat, sens=sens, est_sat=est_sat, os_hat=os_hat, goal=goal)

        # ---- decide the mode ----
        if self.mode == 'detumble' and spin_rate_size < settings.detumble_done_rate:
            self.mode = 'pointing'
            self.pointing_start_time = now
            self.pointing.reset_integral()
        elif self.mode == 'pointing' and spin_rate_size > settings.restart_factor * settings.detumble_done_rate:
            self.mode = 'detumble'
        self.mode_history.append(self.mode)

        if self.mode == 'detumble':
            return bdot_commands

        # soft start: goes from 0 to 1 over ramp_time seconds
        ramp = min(1.0, (now - self.pointing_start_time) / settings.ramp_time)
        return self.pointing.find_u(x_hat, sens, est_sat, os_hat, goal, ramp=ramp)
