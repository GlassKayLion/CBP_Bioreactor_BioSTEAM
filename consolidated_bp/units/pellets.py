# Code for the unit operations for the pellets
from math import ceil

import biosteam as bst
from biosteam.units.decorators import cost


class _PelletEquipment(bst.Unit):
    """Empirical equipment costing; material passes through unchanged.

    Total incoming mass flow, including water and all other species, sets
    capacity. No physical drying, cooling, yield loss, or thermal utility
    model is assumed.

    Purchase costs are 2008 USD (CEPCI 575.4), escalated using bst.CE.
    Installation factors were not supplied: F_BM defaults to 1.
    Machine count is rounded up using the maximum capacity. Feed is shared
    equally among these machines, and each is costed at its actual capacity.
    Capacity and scaling factor are recalculated on every design run.
    Electricity remains rated kW per installed machine.
    """
    _N_ins = 1
    _N_outs = 1
    _skip_simulation_when_inlets_are_empty = False
    _units = {'Pellet feed flow rate': 'kg/hr',
              'Equipment capacity': 'kg/hr',
              'Capacity scaling factor': ''}
    rated_power = 0.

    def _run(self):
        self.outs[0].copy_like(self.ins[0])

    def _design(self):
        flow = float(self.ins[0].F_mass)
        number = ceil(flow / self.maximum_capacity) if flow > 0 else 0
        capacity = flow / number if number else 0.
        self.design_results.update({
            'Pellet feed flow rate': flow,
            'Number of machines': number,
            'Equipment capacity': capacity,
            'Capacity scaling factor': capacity / self.maximum_capacity,
        })

        # Keep the supplied rated power per installed machine.
        # A decorator's kW argument instead scales linearly with throughput.
        self.add_power_utility(number * self.rated_power)


@cost('Equipment capacity', 'Dryer',
      units='kg/hr', S=6000, CE=575.4, cost=430000, n=0.6,
      BM=1, N='Number of machines')
class PelletDryer(_PelletEquipment):
    """Accept the flashed mixed feed, carrying dryer cost and electric demand."""
    maximum_capacity = 13888.9  # kg/hr per machine
    rated_power = 120.


@cost('Equipment capacity', 'Feeder',
      units='kg/hr', S=6000, CE=575.4, cost=44700, n=0.57,
      BM=1, N='Number of machines')
class PelletFeeder(_PelletEquipment):
    maximum_capacity = 6944.4  # kg/hr per machine


@cost('Equipment capacity', 'Pellet mill',
      units='kg/hr', S=6000, CE=575.4, cost=350000, n=0.85,
      BM=1, N='Number of machines')
class PelletMill(_PelletEquipment):
    maximum_capacity = 6944.4  # kg/hr per machine
    rated_power = 300.


@cost('Equipment capacity', 'Pellet cooler',
      units='kg/hr', S=6000, CE=575.4, cost=170000, n=0.58,
      BM=1, N='Number of machines')
class PelletCooler(_PelletEquipment):
    maximum_capacity = 30000.0  # kg/hr per machine
    rated_power = 5.


@cost('Equipment capacity', 'Screener/shaker',
      units='kg/hr', S=6000, CE=575.4, cost=18300, n=0.6,
      BM=1, N='Number of machines')
class PelletScreener(_PelletEquipment):
    maximum_capacity = 14000.0  # kg/hr per machine


@cost('Equipment capacity', 'Bagging system',
      units='kg/hr', S=6000, CE=575.4, cost=450000, n=0.63,
      BM=1, N='Number of machines')
class PelletBagging(_PelletEquipment):
    maximum_capacity = 14000.0  # kg/hr per machine
    rated_power = 40.


@cost('Equipment capacity', 'Conveyor, tanks, etc.',
      units='kg/hr', S=6000, CE=575.4, cost=113000, n=0.75,
      BM=1, N='Number of machines')
class PelletConveyor(_PelletEquipment):
    maximum_capacity = 11666.7  # kg/hr per machine
    # Assign the table's 'Other' power here once; feeder and screener
    # have no separately supplied electricity requirements.
    rated_power = 40.


def create_pellet_system(pellet_feed, ID='pellet_sys',
                         pellets='pellets'):
    """Return a seven-unit system with one pellet product stream.

    Apply project thermo and economic settings before calling. Importing
    this module does not set thermo, CEPCI, or electricity price. Electricity
    OPEX uses the configured utility price and TEA operating hours. Labor,
    maintenance, fuel, and installation costs have not been supplied.
    pellet_feed is the solids-rich bottoms stream from an upstream flash
    treating mixed cake and sludge. Mixing and flashing are performed outside
    this system. All equipment is sized on pellet_feed.F_mass (kg/hr),
    including water. Product composition and moisture equal pellet_feed; the
    dryer retains its empirical cost and power model without further drying.

    Example after the trial's upstream simulation (show() returns None)::

        from consolidated_bp.units.pellets import create_pellet_system
        pellet_sys = create_pellet_system(pellet_feed=flash.outs[1])
        pellet_sys.simulate()
        pellets = pellet_sys.products[0]

    Include pellet_sys in the overall system path for integrated TEA.
    """
    dryer = PelletDryer(f'{ID}_dryer', ins=pellet_feed)
    units = [dryer]
    for suffix, cls in (
        ('feeder', PelletFeeder), ('mill', PelletMill),
        ('cooler', PelletCooler), ('screener', PelletScreener),
        ('bagging', PelletBagging), ('conveyor', PelletConveyor),
    ):
        unit = cls(f'{ID}_{suffix}', ins=units[-1].outs[0],
                   outs=pellets if cls is PelletConveyor else ())
        units.append(unit)
    return bst.System(ID, path=tuple(units))

# Equipment cost correlations: Sultana et al., doi:10.1016/j.biortech.2010.02.011.
# Primary grinding and hammer milling are excluded because upstream processing
# already reduces biomass size. Power ratings retain the supplied OPEX assumptions.
