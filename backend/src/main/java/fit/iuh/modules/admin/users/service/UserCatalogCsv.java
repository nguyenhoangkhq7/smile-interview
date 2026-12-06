package fit.iuh.modules.admin.users.service;

import fit.iuh.modules.admin.users.dto.AdminUserDtos.Summary;

import static fit.iuh.common.CsvCell.text;

final class UserCatalogCsv {
    static final String HEADER = "\uFEFFID,Họ tên,Email,Số điện thoại,Vai trò,Trạng thái,Ngày tham gia,Hồ sơ,Phiên\r\n";

    private UserCatalogCsv() {}

    static String line(Summary user) {
        return String.join(",",
                text(user.id().toString()),
                text(user.fullName()),
                text(user.email()),
                text(user.phone()),
                text(user.role().name()),
                text(user.status().name()),
                text(user.joinedAt().toString()),
                Long.toString(user.profilesCount()),
                Long.toString(user.sessionsCount())) + "\r\n";
    }
}
