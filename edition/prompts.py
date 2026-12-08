from dataclasses import dataclass

from edition.routes import MenuRoutes
from recordings.revisions import FrozenRecording


@dataclass(frozen=True)
class MenuPrompt:
    menu_id: str
    text: str


def build_menu_prompt(menu: MenuRoutes, recordings: dict[str, FrozenRecording]) -> MenuPrompt:
    options = []
    for entry in sorted(menu.entries, key=lambda route: route.key):
        title = recordings[entry.revision_id].title
        options.append(f'按 {entry.key} 听{title}')
    return MenuPrompt(menu.menu_id, '，'.join(options) if options else '暂无可选讲点')
