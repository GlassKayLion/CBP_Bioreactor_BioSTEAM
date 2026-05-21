"""
Unit tests for cbp_reactor.py.

NOTE: test_disc_mill_mass_conservation currently fails because Disc_Mill_Lynd._run
forwards only ins[0]['l'] (liquid phase) to outs[0]; solid and vapour phases are
silently dropped. The assertion added to _run exposes this. Fix the phase forwarding
in _run before expecting this test to pass.
"""
import sys
import pathlib

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

import Cellulosic_Ethanol_BioSTEAM
import biosteam as bst
from cbp_reactor import Disc_Mill_Lynd

chemicals = Cellulosic_Ethanol_BioSTEAM.chemicals_new.create_cellulosic_ethanol_chemicals()
bst.settings.set_thermo(chemicals)


def test_disc_mill_mass_conservation():
    feed = bst.Stream('test_feed',
        Cellulose=1000,
        Water=500,
        CO2=10,
        units='kg/hr'
    )
    mill = Disc_Mill_Lynd('test_mill', ins=feed)
    mill.simulate()
    mass_in  = feed.F_mass
    mass_out = sum(s.F_mass for s in mill.outs)
    assert abs(mass_in - mass_out) < 1e-6, (
        f"Mass not conserved: in={mass_in:.2f}, out={mass_out:.2f}"
    )
