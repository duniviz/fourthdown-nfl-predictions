"""Eligibility checks for publishing QB prop forecasts."""
from live.dk_identity import canonical_player, player_suffix


def same_player(a, b):
    """Known aliases or suffix omission only; conflicting explicit suffixes disagree."""
    aa, bb = canonical_player(a), canonical_player(b)
    sa, sb = player_suffix(a), player_suffix(b)
    return bool(aa and aa == bb and not (sa and sb and sa != sb))


def unique_starter(rows, player_name):
    matches = [r for r in rows if same_player(r.get("player"), player_name)]
    if not matches:
        return None
    # An omitted suffix could match two distinct players; never guess.
    names = {str(r.get("player") or "").strip().casefold() for r in matches}
    if len(names) != 1:
        return None
    # Existing feeds can carry multiple records for a confirmed/projected name.
    confirmed = next((r for r in matches if str(r.get("status") or "").lower() == "confirmed"), None)
    if confirmed:
        return confirmed
    return next((r for r in matches if str(r.get("depth_rank")) == "1"), matches[0])


def verified_qb_starter(starters, game_id, team, player_name):
    """Return a sourced QB1 record, accepting official confirmation or depth rank 1."""
    key = (str(game_id), str(team or "").upper(), "QB")
    rows = starters.get(key, [])
    row = unique_starter(rows, player_name)
    if row is None:
        return None
    if str(row.get("status") or "").lower() == "confirmed":
        return row
    try:
        if int(row.get("depth_rank", 0)) == 1:
            return row
    except (TypeError, ValueError):
        pass
    return None
