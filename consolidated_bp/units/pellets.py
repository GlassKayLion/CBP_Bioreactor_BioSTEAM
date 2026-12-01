# Code for the unit operations for the pellets
from math import ceil

import biosteam as bst
from biosteam.units.decorators import cost


# The project's actual chemical ID uses an underscore.
PELLET_COMPONENTS = (
    'Glucan', 'Galactan', 'Mannan', 'Xylan', 'Arabinan', 'Lignin',
    'Acetate', 'Protein', 'Ash', 'C_thermocellum', 'WWTsludge',
)


class _PelletEquipment(bst.Unit):
    """Empirical equipment costing; material passes through unchanged.

    Only PELLET_COMPONENTS set capacity. Water and other species pass
    through but do not contribute to equipment sizing. No physical drying,
    cooling, yield loss, or thermal utility model is assumed.

    Purchase costs are 2008 USD (CEPCI 575.4), escalated using bst.CE.
    Installation factors were not supplied: F_BM defaults to 1.
    Above the maximum capacity, full-size parallel machines are purchased,
    including unused capacity, following the supplied spreadsheet.
    Electricity is rated kW per installed machine, as in the OPEX table.
    """
    _N_ins = 1
    _N_outs = 1
    _units = {'Pellet solids flow rate': 'kg/hr',
              'Equipment capacity': 'kg/hr'}
    rated_power = 0.
    maximum_capacity = 14583.3

    def _run(self):
        self.outs[0].copy_like(self.ins[0])

    def _design(self):
        # Missing IDs deliberately raise rather than silently under-sizing.
        flow = sum(float(s.imass[ID])
                   for s in self.ins for ID in PELLET_COMPONENTS)
        number = ceil(flow / self.maximum_capacity) if flow > 0 else 0
        self.design_results.update({
            'Pellet solids flow rate': flow,
            'Number of machines': number,
            'Equipment capacity': min(flow, self.maximum_capacity),
        })

        # Keep power per installed machine, as listed in the supplied table.
        # A decorator's kW argument instead scales linearly with throughput.
        self.add_power_utility(number * self.rated_power)


@cost('Equipment capacity', 'Dryer',
      units='kg/hr', S=6000, CE=575.4, cost=430000, n=0.6,
      BM=1, N='Number of machines')
class PelletDryer(_PelletEquipment):
    """Combine cake and sludge, carrying dryer cost and electric demand."""
    _N_ins = 2
    rated_power = 120.

    def _run(self):
        self.outs[0].mix_from(self.ins)


@cost('Equipment capacity', 'Feeder',
      units='kg/hr', S=6000, CE=575.4, cost=44700, n=0.57,
      BM=1, N='Number of machines')
class PelletFeeder(_PelletEquipment):
    pass


@cost('Equipment capacity', 'Pellet mill',
      units='kg/hr', S=6000, CE=575.4, cost=350000, n=0.85,
      BM=1, N='Number of machines')
class PelletMill(_PelletEquipment):
    rated_power = 300.


@cost('Equipment capacity', 'Pellet cooler',
      units='kg/hr', S=6000, CE=575.4, cost=170000, n=0.58,
      BM=1, N='Number of machines')
class PelletCooler(_PelletEquipment):
    rated_power = 5.


@cost('Equipment capacity', 'Screener/shaker',
      units='kg/hr', S=6000, CE=575.4, cost=18300, n=0.6,
      BM=1, N='Number of machines')
class PelletScreener(_PelletEquipment):
    pass


@cost('Equipment capacity', 'Bagging system',
      units='kg/hr', S=6000, CE=575.4, cost=450000, n=0.63,
      BM=1, N='Number of machines')
class PelletBagging(_PelletEquipment):
    rated_power = 40.


@cost('Equipment capacity', 'Conveyor, tanks, etc.',
      units='kg/hr', S=6000, CE=575.4, cost=113000, n=0.75,
      BM=1, N='Number of machines')
class PelletConveyor(_PelletEquipment):
    # Assign the table's 'Other' power here once; feeder and screener
    # have no separately supplied electricity requirements.
    rated_power = 40.


def create_pellet_system(concentrated_cake, ww_sludge, ID='pellet_sys',
                         pellets='pellets'):
    """Return a seven-unit system with one pellet product stream.

    Apply project thermo and economic settings before calling. Importing
    this module does not set thermo, CEPCI, or electricity price. Electricity
    OPEX uses the configured utility price and TEA operating hours. Labor,
    maintenance, fuel, and installation costs have not been supplied.
    Product composition and moisture equal the combined incoming streams.

    Example after the trial's upstream simulation (show() returns None)::

        from consolidated_bp.units.pellets import create_pellet_system
        pellet_sys = create_pellet_system(S401.outs[0], F.S603.outs[1])
        pellet_sys.simulate()
        pellets = pellet_sys.products[0]

    Include pellet_sys in the overall system path for integrated TEA.
    """
    dryer = PelletDryer(f'{ID}_dryer', ins=(concentrated_cake, ww_sludge))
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

"""
CAPEX
Pellet production!	Base scale*	New scale &	Max size*	Max size 	Total required	Scaling exp.*	Base cost*	New cost	Total cost	Total cost
	kg/hr	kg/hr	(ton/yr)	(kg/hr)			($ 2008/equipment)	($ 2008/equipment)	($ 2008 total)	($ 2024 total)
Dryer	6000	27085.4	100000	14583.3	2	0.6	 $430,000 	 $732,641.96 	 $1,465,283.92 	 $2,037,238.67
Feeder	6000	27085.4	50000	14583.3	2	0.57	 $44,700 	 $74,158.29 	 $148,316.57 	 $206,210.04
Pellet Mill	6000	27085.4	50000	14583.3	2	0.85	 $350,000 	 $744,590.97 	 $1,489,181.94 	 $2,070,464.98
Pellet Cooler	6000	27085.4	216000	14583.3	2	0.58	 $170,000 	 $284,549.71 	 $569,099.41 	 $791,240.06
Screener/Shaker	6000	27085.4	100800	14583.3	2	0.6	 $18,300 	 $31,179.88 	 $62,359.76 	 $86,701.09
Bagging System	6000	27085.4	100800	14583.3	2	0.63	 $450,000 	 $787,421.03 	 $1,574,842.07 	 $2,189,561.44
Conveyor, tanks, etc.	6000	27085.4	84000	14583.3	2	0.75	 $113,000 	 $219,967.04 	 $439,934.08 	 $611,656.69



* Values indicated with asterik are from Sultana et al (http://dx.doi.org/10.1016/j.biortech.2010.02.011)
&  The pellet system is scaled to the sum of the mass from concentrated cake from pressure filter and wastewater sludge (BioSTEAM)
! The primary grinder and the hammer mill were excluded because the Sultana et al study assumed that pellets are made from raw biomass bales, but for biochemical conversion, size is already reduced
 to between 0.16 inch - 0.23 inch (Humbird report) before the reactor throat so it is not needed as final size of biomass after hammer mill is 0.25 inch (Campbell et al . https://www.auri.org/wp-content/uploads/2007/11/FINAL-FEASIBILITY-STUDY-GUIDE-11-26-07.pdf)


"""

"""
OPEX

Pellet production	Power req.	Equipment req.	Total power	Energy req. per yr	Electricity cost
	kW		kW	kWh/yr	$/yr
Dryer	120	2	240	2016000	 $163,900.80
Pellet Mill	300	2	600	5040000	 $409,752.00
Pellet Cooler	5	2	10	84000	 $6,829.20
Bagging System	40	2	80	672000	 $54,633.60
Other	40	2	80	672000	 $54,633.60

"""
