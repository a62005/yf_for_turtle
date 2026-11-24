import pytest
from src.handlers.stats_handler import StatsHandler
from src.handlers.matchup_handler import MatchupHandler
from src.handlers.player_handler import PlayerHandler
from src.handlers.misc_handler import MiscHandler
from src.handlers.user_stats_handler import UserStatsHandler
from src.handlers.local_standings_handler import LocalStandingsHandler

def test_handler_instruction_descs():
    assert len(StatsHandler().instruction_desc.strip()) > 0
    assert len(MatchupHandler().instruction_desc.strip()) > 0
    assert len(PlayerHandler().instruction_desc.strip()) > 0
    assert len(MiscHandler().instruction_desc.strip()) > 0
    assert len(UserStatsHandler().instruction_desc.strip()) > 0
    assert len(LocalStandingsHandler().instruction_desc.strip()) > 0
