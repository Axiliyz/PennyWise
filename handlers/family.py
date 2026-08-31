import re
import secrets

from aiogram import Router, F, Bot
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, Message
from sqlalchemy import select, func

from db.engine import async_session
from db.models import User, FamilyGroup, FamilyMember
from keyboards.main import family_main_kb, family_members_kb
from services.limits import check_premium_feature, premium_only_message

router = Router()


class FamilyStates(StatesGroup):
    naming_group = State()
    entering_code = State()


# ---------- Helpers ----------

async def _get_family_info(user_id: int):
    """Return (group, members_with_names, is_owner) or (None, [], False)."""
    async with async_session() as session:
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == user_id)
        )
        membership = result.scalar_one_or_none()
        if not membership:
            return None, [], False

        group = await session.get(FamilyGroup, membership.group_id)
        if not group:
            return None, [], False

        result = await session.execute(
            select(FamilyMember, User)
            .join(User, FamilyMember.user_id == User.id)
            .where(FamilyMember.group_id == group.id)
            .order_by(FamilyMember.joined_at)
        )
        members = []
        for fm, u in result.all():
            name = u.username or str(u.id)
            members.append({"user_id": u.id, "name": name, "is_owner": u.id == group.owner_id})

        return group, members, group.owner_id == user_id


async def _show_family_menu(target, user_id: int, *, edit: bool = False, prefix: str = ""):
    group, members, is_owner = await _get_family_info(user_id)

    if group:
        lines = [f"👨‍👩‍👧 Совместный бюджет: {group.name}\n"]
        lines.append("Участники:")
        for m in members:
            role = " 👑" if m["is_owner"] else ""
            lines.append(f"  • @{m['name']}{role}")
        lines.append(f"\n🔗 Код приглашения: {group.invite_code}")
        text = "\n".join(lines)
        kb = family_members_kb(members, is_owner, user_id)
    else:
        text = (
            "👨‍👩‍👧 Совместный бюджет\n\n"
            "Создайте семейную группу или присоединитесь к существующей.\n"
            "В группе вы будете видеть общую статистику, историю и бюджеты."
        )
        kb = family_main_kb()

    if prefix:
        text = prefix + "\n\n" + text

    if edit:
        await target.edit_text(text, reply_markup=kb)
    else:
        await target.answer(text, reply_markup=kb)


# ---------- Entry ----------

@router.callback_query(F.data == "open_family")
async def open_family(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _show_family_menu(callback.message, callback.from_user.id, edit=True)
    await callback.answer()


@router.callback_query(F.data == "family_back")
async def family_back(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await _show_family_menu(callback.message, callback.from_user.id, edit=True)
    await callback.answer()


# ---------- Create group ----------

@router.callback_query(F.data == "family_create")
async def family_create_start(callback: CallbackQuery, state: FSMContext):
    if not await check_premium_feature(callback.from_user.id):
        await callback.message.answer(premium_only_message("Семейный бюджет"))
        await callback.answer()
        return
    await state.set_state(FamilyStates.naming_group)
    await callback.message.edit_text(
        "✏️ Введите название группы (например: «Семья», «Мы с Олей»):"
    )
    await callback.answer()


@router.message(FamilyStates.naming_group, F.text)
async def family_create_done(message: Message, state: FSMContext):
    name = message.text.strip()[:64]
    if not name:
        await message.answer("Название не может быть пустым.")
        return

    async with async_session() as session:
        # Check if already in a group
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == message.from_user.id)
        )
        if result.scalar_one_or_none():
            await state.clear()
            await message.answer("Вы уже состоите в группе. Сначала покиньте текущую.")
            return

        invite_code = secrets.token_urlsafe(16)
        group = FamilyGroup(
            name=name,
            invite_code=invite_code,
            owner_id=message.from_user.id,
        )
        session.add(group)
        await session.flush()

        session.add(FamilyMember(
            group_id=group.id,
            user_id=message.from_user.id,
        ))
        await session.commit()

    await state.clear()
    await _show_family_menu(
        message, message.from_user.id,
        prefix=f"✅ Группа «{name}» создана!"
    )


# ---------- Join by code ----------

@router.callback_query(F.data == "family_join")
async def family_join_start(callback: CallbackQuery, state: FSMContext):
    if not await check_premium_feature(callback.from_user.id):
        await callback.message.answer(premium_only_message("Семейный бюджет"))
        await callback.answer()
        return
    await state.set_state(FamilyStates.entering_code)
    await callback.message.edit_text(
        "🔗 Введите код приглашения:"
    )
    await callback.answer()


@router.message(FamilyStates.entering_code, F.text)
async def family_join_done(message: Message, state: FSMContext):
    code = message.text.strip()

    if not re.match(r'^[A-Za-z0-9_-]{6,30}$', code):
        await message.answer("❌ Некорректный формат кода.")
        return

    async with async_session() as session:
        # Check if already in a group
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == message.from_user.id)
        )
        if result.scalar_one_or_none():
            await state.clear()
            await message.answer("Вы уже состоите в группе. Сначала покиньте текущую.")
            return

        result = await session.execute(
            select(FamilyGroup).where(FamilyGroup.invite_code == code)
        )
        group = result.scalar_one_or_none()
        if not group:
            await message.answer("❌ Группа с таким кодом не найдена. Проверьте код и попробуйте снова.")
            return

        session.add(FamilyMember(
            group_id=group.id,
            user_id=message.from_user.id,
        ))
        await session.commit()

    await state.clear()
    await _show_family_menu(
        message, message.from_user.id,
        prefix=f"✅ Вы присоединились к группе «{group.name}»!"
    )


# ---------- Join via deep link ----------

async def handle_join_deeplink(message: Message, code: str):
    """Called from start.py when /start join_XXXX is received."""
    if not await check_premium_feature(message.from_user.id):
        await message.answer(premium_only_message("Семейный бюджет"))
        return
    async with async_session() as session:
        # Check if already in a group
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == message.from_user.id)
        )
        if result.scalar_one_or_none():
            await message.answer("Вы уже состоите в группе. Сначала покиньте текущую.")
            return

        result = await session.execute(
            select(FamilyGroup).where(FamilyGroup.invite_code == code)
        )
        group = result.scalar_one_or_none()
        if not group:
            await message.answer("❌ Ссылка-приглашение недействительна.")
            return

        session.add(FamilyMember(
            group_id=group.id,
            user_id=message.from_user.id,
        ))
        await session.commit()

    await message.answer(f"✅ Вы присоединились к группе «{group.name}»!")


# ---------- Kick member (owner only) ----------

@router.callback_query(F.data.startswith("family_kick_"))
async def family_kick(callback: CallbackQuery):
    try:
        target_id = int(callback.data.split("_")[2])
    except (IndexError, ValueError):
        await callback.answer("Некорректный запрос.", show_alert=True)
        return

    async with async_session() as session:
        # Verify caller is owner
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        my_membership = result.scalar_one_or_none()
        if not my_membership:
            await callback.answer("Вы не в группе.", show_alert=True)
            return

        group = await session.get(FamilyGroup, my_membership.group_id)
        if not group or group.owner_id != callback.from_user.id:
            await callback.answer("Только создатель может исключать.", show_alert=True)
            return

        if target_id == callback.from_user.id:
            await callback.answer("Нельзя исключить себя.", show_alert=True)
            return

        result = await session.execute(
            select(FamilyMember).where(
                FamilyMember.group_id == group.id,
                FamilyMember.user_id == target_id,
            )
        )
        member = result.scalar_one_or_none()
        if member:
            await session.delete(member)
            await session.commit()

    await _show_family_menu(callback.message, callback.from_user.id, edit=True, prefix="✅ Участник исключён.")
    await callback.answer()


# ---------- Leave group ----------

@router.callback_query(F.data == "family_leave")
async def family_leave(callback: CallbackQuery):
    async with async_session() as session:
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        membership = result.scalar_one_or_none()
        if not membership:
            await callback.answer("Вы не в группе.", show_alert=True)
            return

        group = await session.get(FamilyGroup, membership.group_id)

        # If owner leaves, disband the group
        if group and group.owner_id == callback.from_user.id:
            result = await session.execute(
                select(FamilyMember).where(FamilyMember.group_id == group.id)
            )
            all_members = result.scalars().all()
            for m in all_members:
                await session.delete(m)
            await session.delete(group)
            await session.commit()
            prefix = "✅ Группа расформирована."
        else:
            await session.delete(membership)
            await session.commit()
            prefix = "✅ Вы покинули группу."

    await _show_family_menu(callback.message, callback.from_user.id, edit=True, prefix=prefix)
    await callback.answer()


# ---------- Refresh invite code (owner) ----------

@router.callback_query(F.data == "family_new_code")
async def family_new_code(callback: CallbackQuery):
    async with async_session() as session:
        result = await session.execute(
            select(FamilyMember).where(FamilyMember.user_id == callback.from_user.id)
        )
        membership = result.scalar_one_or_none()
        if not membership:
            await callback.answer("Вы не в группе.", show_alert=True)
            return

        group = await session.get(FamilyGroup, membership.group_id)
        if not group or group.owner_id != callback.from_user.id:
            await callback.answer("Только создатель может обновить код.", show_alert=True)
            return

        group.invite_code = secrets.token_urlsafe(16)
        await session.commit()

    await _show_family_menu(callback.message, callback.from_user.id, edit=True, prefix="🔄 Код приглашения обновлён.")
    await callback.answer()
