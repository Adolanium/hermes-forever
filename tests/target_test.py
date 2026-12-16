"""Offline: Forever NPC portrait menu, editable question and conversation routing.

Run with python tests/target_test.py (lupa, no game, gateway or model calls).
"""
import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from sim import ROOT, Sim, hermeswow

TARGET_API = """
function GetLocale() return 'esES' end
STUB.target = { guid = 'Creature-1-2-3-4-123-5', name = 'Vigía del bosque', level = 23, kind = 'Humanoide' }
STUB.zone = 'Bosque de Elwynn'
STUB.restricted = {}
function issecretvalue(value) return rawequal(value, STUB.restricted) end
function UnitExists(unit) assert(unit == 'target'); return STUB.target ~= nil end
function UnitIsPlayer(unit) assert(unit == 'target'); return STUB.target.player == true end
function UnitPlayerControlled(unit) assert(unit == 'target'); return STUB.target.controlled == true end
function UnitGUID(unit) assert(unit == 'target'); return STUB.target.guid end
function UnitName(unit) assert(unit == 'target'); return STUB.target.name end
function UnitLevel(unit) assert(unit == 'target'); return STUB.target.level end
function UnitCreatureType(unit) assert(unit == 'target'); return STUB.target.kind end
function GetRealZoneText() return STUB.zone end
function hooksecurefunc() end

STUB.questReads, STUB.objectiveReads, STUB.have = 0, 0, 1
STUB.quests = {
    { isHeader = true, questID = 0, title = 'Header' },
    { questID = 42, title = 'Colmillos del bosque' },
    { questID = 43, title = 'Misión terminada' },
    { questID = 44, title = 'Hidden quest', isHidden = true },
    { questID = 45, title = 'Entrega sin objetivos' },
}
C_QuestLog = {
    GetNumQuestLogEntries = function() STUB.questReads = STUB.questReads + 1; return #STUB.quests, 4 end,
    GetInfo = function(index) return STUB.quests[index] end,
    IsComplete = function(id) return id == 43 end,
    GetQuestObjectives = function(id)
        STUB.objectiveReads = STUB.objectiveReads + 1
        if id ~= 42 then return nil end
        return {
            { text = '|cffabcdefColmillos|r', type = 'item', numFulfilled = STUB.have, numRequired = 8, finished = false },
            { text = 'Lobos', type = 'monster', numFulfilled = 2, numRequired = 5, finished = false },
            { text = 'Llave conseguida', type = 'item', numFulfilled = 1, numRequired = 1, finished = true },
            { text = 'Frasco obtenido', type = 'item', numFulfilled = 1, numRequired = 1, finished = false },
            { text = 'Habla con la vigía', type = 'event', numFulfilled = 0, numRequired = 0, finished = false },
        }
    end,
}

-- Keep widget introspection in the fixture, not in the addon.
STUB.questChecks = {}
local Create = CreateFrame
function CreateFrame(kind, name, parent, template)
    local frame = Create(kind, name, parent, template)
    frame.SetParent = function(self, owner) self._parent = owner end
    if kind == 'CheckButton' then table.insert(STUB.questChecks, frame) end
    return frame
end
function STUB.PopupCheck()
    for _, check in ipairs(STUB.questChecks) do
        if STUB.dialog.insertedFrame and (check == STUB.dialog.insertedFrame
                or check._parent == STUB.dialog.insertedFrame) then return check end
    end
end

STUB.menuHooks = {}
Menu = { ModifyMenu = function(tag, fn)
    assert(not STUB.menuHooks[tag], 'menu hook installed twice')
    STUB.menuHooks[tag] = fn
end }
local function Description(entries)
    return {
        SetScrollMode = function() end,
        CreateButton = function(_, label, callback)
            local children = {}
            local item = Description(children)
            item.children, item.click = children, callback
            entries[label] = item
            return item
        end,
    }
end
function STUB.PortraitMenu(tag, context)
    local entries = {}
    local fn = STUB.menuHooks[tag]
    if fn then fn(nil, Description(entries), context) end
    return entries
end

function StaticPopup_FindVisible(which)
    local dialog = STUB.dialog
    if dialog and dialog.which == which and dialog:IsShown() then return dialog end
end
function StaticPopup_Show(which, a, b, data, insertedFrame)
    local info = assert(StaticPopupDialogs[which])
    local dialog = STUB.New('Frame')
    local edit = STUB.New('EditBox', nil, dialog)
    edit.GetParent = function() return dialog end
    dialog.GetEditBox = function() return edit end
    dialog.which, dialog.data, dialog.insertedFrame = which, data, insertedFrame
    if insertedFrame then insertedFrame:SetParent(dialog); insertedFrame:Show() end
    dialog._text = string.format(info.text, a, b)
    dialog:SetScript('OnHide', function(self)
        if info.OnHide then info.OnHide(self, self.data) end
        edit:SetText('')
        edit:ClearFocus()
        if self.insertedFrame then
            self.insertedFrame:Hide(); self.insertedFrame:SetParent(nil); self.insertedFrame = nil
        end
    end)
    STUB.dialog = dialog
    if info.OnShow then info.OnShow(dialog, data) end
    return dialog
end
function StaticPopup_OnClick(dialog, index)
    if not dialog:IsShown() then return end
    local info = StaticPopupDialogs[dialog.which]
    local callback = index == 1 and info.OnAccept or info.OnCancel
    if not callback or not callback(dialog, dialog.data) then dialog:Hide() end
end
"""


class TargetQuestionTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory(prefix="hermeswow-target-"))
        self.addons = Path(tmp) / 'AddOns'
        shutil.copytree(ROOT / 'addon' / 'HermesWoW', self.addons / 'HermesWoW')
        self.sim = Sim(self.addons)
        self.H = self.sim.H
        self.lua = self.sim.lua
        self.g: Any = self.lua.globals()
        self.lua.execute(TARGET_API)
        self.sim.fire('ADDON_LOADED', 'HermesWoW')
        self.sim.fire('PLAYER_LOGIN')
        self.lua.execute("""HermesWoW.ApplyInbox({ now = time(), tok = HermesWoW.db.token, acks = { 1 },
            gw = { state = 'connected' }, sessions = {
            { id = 'work', title = 'Trabajo', n = 1 },
            { id = 'wow', title = 'WoW', n = 2 },
        } }); HermesWoW.db.selected = 'work'; HermesWoW.db.context = true""")

    def entries(self, context="{fromTargetFrame=true, unit='target'}", tag='MENU_UNIT_TARGET'):
        return self.g.STUB.PortraitMenu(tag, self.lua.eval(context))

    def menu(self):
        item = self.entries()['Preguntar a Hermes']
        self.assertIsNotNone(item, 'the native NPC portrait menu has no Hermes action')
        return item.children

    def select(self, destination=None):
        entries = self.menu()
        if destination is None:
            entries['Nueva conversación'].click()
        else:
            entries['Conversación existente'].children[destination].click()
        popup = self.g.STUB.dialog
        self.assertIsNotNone(popup, 'the destination must open a quick question box')
        self.assertTrue(popup.IsShown(popup))
        self.assertEqual(self.H.PendingRecords(), 0, 'choosing a destination must not send yet')
        return popup, popup.GetEditBox(popup)

    def change_target(self):
        self.lua.execute("STUB.target.guid = 'Creature-1-2-3-4-567-8'; STUB.target.name = 'Otro NPC'; STUB.zone = 'Otra zona'")

    def read_record(self):
        frame = self.sim.strip_payload()
        assert frame is not None, 'send must reach the real pixel encoder'
        record, = hermeswow.parse_frame(frame[1])
        _, rid, _op, _sid, mid, part, total, payload = record
        self.assertEqual((rid, part, total), (mid, '1', '1'))
        text, separator, extra = payload.partition(hermeswow.GS)
        self.assertTrue(separator)
        self.assertNotIn(hermeswow.GS, extra, 'must not attach a screenshot')
        self.assertTrue(self.H.db.sends[int(mid)].quick)
        self.assertEqual(self.H.db.selected, 'work')
        return record, text, extra

    def quest_check(self):
        check = self.g.STUB.PopupCheck()
        self.assertIsNotNone(check, 'the question box must offer a quest context checkbox')
        return check

    def test_quest_context_is_off_by_default_even_with_game_info_enabled(self):
        popup, edit = self.select()
        check = self.quest_check()
        self.assertFalse(check.GetChecked(check))
        edit.SetText(edit, '¿Qué suelta?')
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertEqual(self.g.STUB.questReads, 0)
        self.assertEqual(self.g.STUB.objectiveReads, 0)
        _, _, extra = self.read_record()
        self.assertNotIn('quest item', extra.lower())
        self.assertNotIn('Colmillos', extra)

    def test_opt_in_adds_current_unfinished_item_objectives_and_not_other_data(self):
        popup, edit = self.select('WoW')
        check = self.quest_check()
        check.SetChecked(check, True)
        self.assertEqual(self.g.STUB.questReads, 0)
        self.assertEqual(self.H.PendingRecords(), 0)
        self.change_target()
        self.g.STUB.have = 3
        edit.SetText(edit, '¿Este bicho suelta algo que me falta?')
        self.g.StaticPopupDialogs[popup.which].EditBoxOnEnterPressed(edit, popup.data)
        record, text, extra = self.read_record()
        self.assertEqual(record[2:4], ['send', 'wow'])
        self.assertEqual(text, '¿Este bicho suelta algo que me falta?')
        self.assertIn('Target: Vigía del bosque', extra)
        self.assertNotIn('Otro NPC', extra)
        self.assertIn('Colmillos del bosque', extra)
        self.assertIn('Colmillos [3/8]', extra)
        self.assertIn('confirm', extra.lower())
        self.assertEqual(self.g.STUB.questReads, 1)
        for forbidden in ('Misión terminada', 'Hidden quest', 'Lobos', 'Llave conseguida',
                          'Frasco obtenido', 'Habla con la vigía', 'Quest log:', 'coordinates', '|cff'):
            self.assertNotIn(forbidden, extra)

    def test_cancelling_does_not_read_quests_and_resets_the_checkbox(self):
        popup, edit = self.select()
        check = self.quest_check()
        check.SetChecked(check, True)
        edit.SetText(edit, 'No mandar')
        self.g.StaticPopup_OnClick(popup, 2)
        self.assertFalse(popup.IsShown(popup))
        self.assertEqual(self.H.PendingRecords(), 0)
        self.assertEqual(self.g.STUB.questReads, 0)
        self.select()
        fresh_check = self.quest_check()
        self.assertFalse(fresh_check.GetChecked(fresh_check))

    def test_quest_context_budget_bounds_localized_objective_text(self):
        popup, edit = self.select()
        check = self.quest_check()
        check.SetChecked(check, True)
        self.lua.execute("""
            C_QuestLog.GetNumQuestLogEntries = function() return 10000 end
            C_QuestLog.GetInfo = function(index) return { questID = index, title = string.rep('É', 300) } end
            C_QuestLog.IsComplete = function() return false end
            C_QuestLog.GetQuestObjectives = function(id)
                STUB.objectiveReads = STUB.objectiveReads + 1
                return {{ text = 'Objeto ' .. id .. ' ' .. string.rep('á', 300), type = 'item',
                          numFulfilled = 0, numRequired = 2, finished = false }}
            end
        """)
        edit.SetText(edit, '¿Qué me falta?')
        self.g.StaticPopup_OnClick(popup, 1)
        _, _, extra = self.read_record()
        self.assertIn('Objeto 1 ', extra)
        self.assertIn('omitted', extra.lower())
        self.assertLessEqual(len(extra.encode('utf-8')), 2200)
        self.assertLessEqual(self.g.STUB.objectiveReads, 128)

    def test_missing_quest_api_is_not_reported_as_no_items_needed(self):
        self.g.C_QuestLog = None
        popup, edit = self.select()
        check = self.quest_check()
        check.SetChecked(check, True)
        edit.SetText(edit, '¿Qué me falta?')
        self.g.StaticPopup_OnClick(popup, 1)
        _, _, extra = self.read_record()
        self.assertIn('unavailable', extra.lower())
        self.assertNotIn('no unfinished', extra.lower())

    def test_incomplete_quest_data_is_distinct_from_no_pending_items(self):
        for complete in (False, True):
            with self.subTest(complete=complete):
                sent = self.H.db.nextId
                if not complete:
                    self.g.STUB.have = 8  # All known item objectives done, but quest 45 has no data.
                else:
                    self.lua.execute("STUB.quests = {}; HermesWoW.db.sends = {}")
                popup, edit = self.select()
                check = self.quest_check()
                check.SetChecked(check, True)
                edit.SetText(edit, f'¿Qué me falta? {sent}')
                self.g.StaticPopup_OnClick(popup, 1)
                _, _, extra = self.read_record()
                self.assertEqual('no unfinished' in extra.lower(), complete)
                self.assertEqual('unavailable' in extra.lower(), not complete)
                self.lua.execute(f"""HermesWoW.ApplyInbox({{ now = time(), tok = HermesWoW.db.token,
                    acks = {{ {sent} }} }})""")

    def test_existing_destination_round_trip_uses_the_chosen_npc_and_session(self):
        popup, edit = self.select('WoW')
        self.assertIn('Vigía del bosque', popup.GetText(popup))
        self.assertIn('WoW', popup.GetText(popup))
        self.assertEqual(edit.GetText(edit), '')
        self.assertTrue(edit.HasFocus(edit))
        self.change_target()
        edit.SetText(edit, '¿Para qué sirve este NPC?')
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertFalse(popup.IsShown(popup))
        record, text, extra = self.read_record()
        self.assertEqual(record[2:4], ['send', 'wow'])
        self.assertEqual(text, '¿Para qué sirve este NPC?')
        self.assertEqual(extra.splitlines(), ['[World of Warcraft: Forever target snapshot; game data only]',
            'Target: Vigía del bosque', 'Level: 23', 'Creature type: Humanoide', 'Zone: Bosque de Elwynn'])
        self.assertNotIn('Creature-1-', extra)
        slot = self.addons / 'HermesWoW_S001' / 'Inbox.lua'
        slot.parent.mkdir()
        slot.touch()
        bridge = hermeswow.Companion(SimpleNamespace(addons=self.addons, state=self.addons / 'state.json', inject=True))
        calls = []

        class Gateway:
            async def rpc(self, method, **kwargs):
                calls.append((method, kwargs))
                return {'status': 'started', 'admission_id': 'target-admission'}

        async def round_trip():
            await bridge.handle_record(record)
            job, = bridge.store.data['jobs']
            view = bridge.views['wow'] = hermeswow.View('wow')
            view.subscription = 'test-subscription'
            bridge.watch('wow')
            bridge.client = Gateway()
            await bridge.run_job(job)
            bridge.on_event(view, 'message.complete', {'text': 'Es la vigía del pueblo.'},
                            {'admission_id': 'target-admission'})
            bridge.publish()

        asyncio.run(round_trip())
        (method, request), = calls
        self.assertEqual((method, request['session_id'], request['text']), ('prompt.submit', 'wow', text))
        self.assertEqual(request['api_text'], extra + '\n\n' + text)
        self.assertNotIn('attachments', request)
        self.H.LoadSlot()
        self.assertEqual(self.H.PendingRecords(), 0)
        self.assertEqual(sum('Es la vigía del pueblo.' in line for line in self.g.STUB.chat.values()), 1)

    def test_new_destination_can_submit_with_enter_and_keeps_current_selection(self):
        popup, edit = self.select()
        self.assertIn('Nueva conversación', popup.GetText(popup))
        edit.SetText(edit, '¿Puedo con él solo?')
        self.g.StaticPopupDialogs[popup.which].EditBoxOnEnterPressed(edit, popup.data)
        record, text, _ = self.read_record()
        self.assertEqual(record[2:4], ['new', ''])
        self.assertEqual(text, '¿Puedo con él solo?')
        self.assertFalse(popup.IsShown(popup))
        mid = int(record[4])
        slot = self.addons / 'HermesWoW_S001' / 'Inbox.lua'
        slot.parent.mkdir()
        slot.touch()
        bridge = hermeswow.Companion(SimpleNamespace(addons=self.addons, state=self.addons / 'state.json', inject=True))
        tok = self.H.db.token
        # Open is what sets the companion's selected view and its history window.
        work_rows = [{'r': 'assistant', 't': f'History {i + 1}'} for i in range(24)]

        class Gateway:
            async def rpc(self, method, **kwargs):
                if method == 'session.create':
                    return {'session_id': 'new-wow', 'subscription_id': 'new-subscription'}
                if method == 'prompt.submit':
                    return {'status': 'started', 'admission_id': 'target-admission'}
                raise AssertionError(method)

        async def round_trip():
            await bridge.handle_record([tok, '999', 'open', 'work', '40'])
            await asyncio.sleep(0)
            bridge.views['work'].rows = work_rows
            bridge.publish()
            self.lua.execute(slot.read_text('utf-8'))
            self.H.ApplyInbox(self.g.HermesWoW_Inbox)
            self.assertEqual(self.H.View('work').shown, len(work_rows))
            await bridge.handle_record(record)
            job, = bridge.store.data['jobs']
            bridge.client = Gateway()
            await bridge.run_job(job)
            bridge.publish()

        asyncio.run(round_trip())
        self.lua.execute(slot.read_text('utf-8'))
        self.H.ApplyInbox(self.g.HermesWoW_Inbox)
        self.assertEqual(self.H.db.selected, 'work')
        self.assertEqual(self.H.db.sends[mid].sid, 'new-wow')
        self.assertEqual(self.H.View('work').shown, len(work_rows), 'the open history must not be demoted')

    def test_normal_new_message_still_opens_the_created_session(self):
        mid = self.H.Send(None, 'Pregunta normal')
        self.assertIsNotNone(mid)
        frame = self.sim.strip_payload()
        assert frame is not None
        record, = hermeswow.parse_frame(frame[1])
        bridge = hermeswow.Companion(SimpleNamespace(addons=self.addons, state=self.addons / 'state.json', inject=True))
        tok = self.H.db.token
        rows = [{'role': 'assistant', 'content': f'History {i + 1}'} for i in range(24)]

        class Gateway:
            async def rpc(self, method, **kwargs):
                if method in ('session.create', 'session.resume'):
                    return {'session_id': 'foreground', 'subscription_id': 'foreground-subscription', 'messages': rows}
                if method == 'prompt.submit':
                    return {'status': 'started', 'admission_id': 'foreground-admission'}
                raise AssertionError(method)

        def apply_inbox():
            self.lua.execute(bridge.inbox())
            self.H.ApplyInbox(self.g.HermesWoW_Inbox)

        async def round_trip():
            await bridge.handle_record(record)
            job, = bridge.store.data['jobs']
            bridge.client = Gateway()
            await bridge.run_job(job)
            apply_inbox()
            self.assertEqual(self.H.db.selected, 'foreground')
            opened = self.sim.strip_payload()
            assert opened is not None
            request, = hermeswow.parse_frame(opened[1])
            self.assertEqual(request[2:4], ['open', 'foreground'])
            await bridge.handle_record(request)
            await asyncio.sleep(0)
            apply_inbox()

        asyncio.run(round_trip())
        self.assertEqual(bridge.selected[tok], 'foreground')
        view = self.H.View('foreground')
        self.assertEqual(view.shown, len(rows) + 1)
        self.assertEqual(view.msgs[1].t, 'History 1')
        self.assertEqual(view.msgs[view.shown].t, 'Pregunta normal')

    def test_blank_question_stays_open_and_escape_does_not_send(self):
        popup, edit = self.select()
        edit.SetText(edit, '  ')
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertTrue(popup.IsShown(popup))
        self.assertEqual(self.H.PendingRecords(), 0)
        edit.SetText(edit, 'Esto no debe salir')
        self.assertIsNotNone(popup.data.extra)
        self.g.StaticPopupDialogs[popup.which].EditBoxOnEscapePressed(edit, popup.data)
        self.assertFalse(popup.IsShown(popup))
        self.assertIsNone(popup.data.extra)
        self.assertEqual(self.H.PendingRecords(), 0)
        fresh, new_edit = self.select()
        self.assertTrue(fresh.IsShown(fresh))
        self.assertEqual(new_edit.GetText(new_edit), '')

    def test_changing_target_before_selecting_destination_does_not_open_or_send(self):
        entries = self.menu()
        self.change_target()
        entries['Nueva conversación'].click()
        self.assertIsNone(self.g.STUB.dialog)
        self.assertEqual(self.H.PendingRecords(), 0)

    def test_target_menu_only_appears_for_the_native_readable_npc_portrait(self):
        self.menu()
        for context, tag in [("{unit='target'}", 'MENU_UNIT_TARGET'),
                             ("{fromTargetFrame=true, unit='focus'}", 'MENU_UNIT_TARGET'),
                             ("{fromTargetFrame=true, unit='target'}", 'MENU_UNIT_PLAYER')]:
            self.assertEqual(list(self.entries(context, tag).keys()), [])
        for mutation in ("STUB.target.player = true", "STUB.target.controlled = true",
                         "STUB.target.guid = STUB.restricted", "STUB.target = nil"):
            with self.subTest(mutation=mutation):
                self.lua.execute("STUB.target = {guid = 'Creature-1-2-3-4-123-5', name = 'NPC'}; " + mutation)
                self.assertEqual(list(self.entries().keys()), [])
        self.assertEqual(self.H.PendingRecords(), 0)

    def test_destination_disappearing_after_typing_never_switches_conversation(self):
        popup, edit = self.select('WoW')
        edit.SetText(edit, '¿Para qué sirve?')
        self.lua.execute("""HermesWoW.ApplyInbox({ now = time(), tok = HermesWoW.db.token,
            sessions = {{ id = 'work', title = 'Trabajo', n = 1 }} })""")
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertEqual(self.H.PendingRecords(), 0)
        self.assertTrue(popup.IsShown(popup))
        self.assertEqual(edit.GetText(edit), '¿Para qué sirve?')

    def test_optional_fields_are_omitted_and_more_game_info_is_not_used(self):
        self.lua.execute("STUB.target.level = -1; STUB.target.kind = STUB.restricted; GetRealZoneText = nil")
        popup, edit = self.select()
        edit.SetText(edit, '¿Quién es?')
        self.g.StaticPopup_OnClick(popup, 1)
        _, _, extra = self.read_record()
        self.assertEqual(extra.splitlines()[1:], ['Target: Vigía del bosque'])

    def test_combat_releases_keyboard_without_sending_or_losing_the_draft(self):
        popup, edit = self.select()
        edit.SetText(edit, 'Voy a esperar.')
        self.sim.fire('PLAYER_REGEN_DISABLED')
        self.assertFalse(edit.HasFocus(edit))
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertTrue(popup.IsShown(popup))
        self.assertEqual(edit.GetText(edit), 'Voy a esperar.')
        self.assertEqual(self.H.PendingRecords(), 0)
        self.sim.fire('PLAYER_REGEN_ENABLED')
        self.g.StaticPopup_OnClick(popup, 1)
        self.assertEqual(self.read_record()[1], 'Voy a esperar.')


if __name__ == '__main__':
    unittest.main()
