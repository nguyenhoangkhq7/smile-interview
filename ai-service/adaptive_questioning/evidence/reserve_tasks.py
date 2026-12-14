"""Self-contained reserve scenarios; all decisive facts are visible to the candidate."""
from .code_runner import CodingSpec, CodingTestCase, SupportedLanguage


def compiled_sum(language: SupportedLanguage, advanced: bool) -> tuple[str, CodingSpec]:
    condition = "x > 0" if advanced else "true"
    programs = {
        "java": 'import java.util.*; public class Main { public static void main(String[] args) { '
                'Scanner s=new Scanner(System.in); int n=s.nextInt(); long total=0; '
                f'for(int i=0;i<n;i++){{long x=s.nextLong();if({condition})total+=x;}} '
                'System.out.println(total); } }',
        "cpp": '#include <iostream>\nint main(){int n;std::cin>>n;long long total=0,x;'
               f'for(int i=0;i<n;i++){{std::cin>>x;if({condition})total+=x;}}'
               'std::cout<<total<<"\\n";}',
        "go": 'package main\nimport "fmt"\nfunc main(){var n int;fmt.Scan(&n);var total,x int64;'
              f'for i:=0;i<n;i++{{fmt.Scan(&x);if {condition} {{total+=x}}}};fmt.Println(total)}}',
    }
    text = ("Viết một chương trình tính tổng giá trị đơn hàng: stdin gồm số nguyên n (0 đến 100) ở dòng đầu, "
            "sau đó là n số nguyên có trị tuyệt đối không quá 1000, cách nhau bởi khoảng trắng. "
            + ("Bỏ qua giá trị không dương. " if advanced else "Cộng tất cả giá trị. ")
            + "In đúng một số nguyên là tổng; n bằng 0 thì in 0?")
    return text, CodingSpec(language=language, reference_solution=programs[language],
        starter_code={"java": "public class Main { public static void main(String[] args) {\n\n} }",
                      "cpp": "#include <iostream>\nint main(){\n\n}",
                      "go": 'package main\nimport "fmt"\nfunc main(){\n_ = fmt.Println\n}'}[language],
        sample_tests=[CodingTestCase(input_data="3\n1 2 3\n", expected_output="6")],
        hidden_tests=[CodingTestCase(input_data="0\n", expected_output="0"),
                      CodingTestCase(input_data="4\n2 -1 0 4\n", expected_output="6" if advanced else "5")])


def bounded_design(skill: str, focus: str, difficulty: int) -> str:
    if any(term in (skill + " " + focus).casefold() for term in ("redis", "cache", "caching")):
        if difficulty >= 3:
            return ("API giá sản phẩm phải trả trong 80 ms ở p99 và giá không cũ quá 5 giây; PostgreSQL mất 120 ms "
                    "ở p99 khi đọc trực tiếp. Redis đọc 5 ms nhưng có thể mất kết nối 30 giây; không được trả giá cũ "
                    "để chốt đơn. Bạn chọn chính sách cache và xử lý khi Redis lỗi thế nào, chấp nhận đánh đổi nào "
                    "giữa thời gian phản hồi và tính sẵn sàng để giữ giới hạn độ cũ?")
        if difficulty == 2:
            return ("API giá sản phẩm dùng PostgreSQL: trang xem cho phép giá cũ tối đa 5 giây, nhưng bước chốt đơn "
                    "phải lấy giá hiện tại. Bạn chọn chính sách đọc trực tiếp hay cache-aside Redis cho hai đường đọc "
                    "này thế nào và chấp nhận đánh đổi gì giữa độ mới và số lần đọc database?")
        return ("API đọc chi tiết sản phẩm từ PostgreSQL, giá hiển thị được phép cũ tối đa 5 giây. "
                "Bạn chọn đọc trực tiếp PostgreSQL hay cache-aside Redis với TTL 5 giây, "
                "và chấp nhận đánh đổi gì giữa độ mới dữ liệu và số lần đọc database?")
    constraints = ("Hai vùng đồng bộ trễ 3 giây, phản hồi cần trong 100 ms và không được tạo đơn trùng khi mất kết nối. "
                   if difficulty >= 3 else "Cùng request_id nhưng payload khác phải bị từ chối. " if difficulty == 2 else "")
    return (f"Một dịch vụ dùng {skill} nhận lại cùng yêu cầu tạo đơn sau lỗi mạng; mỗi yêu cầu có request_id ổn định. "
            + constraints +
            "Bạn chọn cơ chế kiểm tra request_id trước khi ghi hay ràng buộc duy nhất ngay tại nơi lưu dữ liệu, "
            "và chấp nhận đánh đổi gì khi hai yêu cầu trùng đến đồng thời?")


def bounded_diagnostics(skill: str) -> tuple[str, ...]:
    return (
        f"Một API dùng {skill} phải trả dữ liệu riêng theo user_id. Cache dùng khóa cố định 'profile' cho mọi "
        "người dùng; người B gọi sau người A thì nhận dữ liệu A. Nguyên nhân trực tiếp của kết quả sai là gì?",
        f"Trong một ứng dụng dùng {skill}, API trả JSON {{\"items\":[{{\"id\":1}}]}} nhưng phía hiển thị đọc "
        "response.data rồi mặc định thành [] nếu không có. HTTP 200, giao diện không hiện bản ghi nào. "
        "Từ dữ kiện này, nguyên nhân trực tiếp là gì?",
        f"Một ứng dụng dùng {skill} phải giữ dữ liệu của trang đang chọn. Log: request trang 1 gửi lúc 0 ms, "
        "request trang 2 gửi lúc 10 ms; trang 2 trả về lúc 30 ms, trang 1 trả về lúc 80 ms. "
        "Mọi response đều ghi thẳng vào state; cuối cùng UI hiện trang 1. Nguyên nhân gốc của lỗi là gì?",
    )
