import 'dart:convert';

import 'package:firebase_auth/firebase_auth.dart';
import 'package:http/http.dart' as http;

import 'api_service.dart';

const appointmentStatuses = <String, String>{
  'requested': 'Awaiting confirmation',
  'confirmed': 'Confirmed',
  'rejected': 'Declined',
  'cancelled': 'Cancelled',
  'completed': 'Completed',
  'expired': 'Expired',
};

class AppointmentSlot {
  final String id;
  final DateTime startsAt;
  final DateTime endsAt;
  final bool available;

  const AppointmentSlot({
    required this.id,
    required this.startsAt,
    required this.endsAt,
    required this.available,
  });

  factory AppointmentSlot.fromJson(Map<String, dynamic> json) {
    return AppointmentSlot(
      id: json['id'] as String,
      startsAt: DateTime.parse(json['starts_at'] as String).toUtc(),
      endsAt: DateTime.parse(json['ends_at'] as String).toUtc(),
      available: json['is_available'] as bool,
    );
  }
}

class ProfessionalAppointment {
  final String id;
  final String assignmentId;
  final String slotId;
  final DateTime startsAt;
  final DateTime endsAt;
  final String status;
  final String mode;

  const ProfessionalAppointment({
    required this.id,
    required this.assignmentId,
    required this.slotId,
    required this.startsAt,
    required this.endsAt,
    required this.status,
    required this.mode,
  });

  factory ProfessionalAppointment.fromJson(Map<String, dynamic> json) {
    return ProfessionalAppointment(
      id: json['id'] as String,
      assignmentId: json['assignment_id'] as String,
      slotId: json['slot_id'] as String,
      startsAt: DateTime.parse(json['starts_at'] as String).toUtc(),
      endsAt: DateTime.parse(json['ends_at'] as String).toUtc(),
      status: json['status'] as String,
      mode: json['consultation_mode'] as String,
    );
  }

  bool get isOpen => status == 'requested' || status == 'confirmed';

  List<String> actions(String role, DateTime now) {
    if (!isOpen) return [];

    final result = <String>[];

    if (role == 'doctor') {
      if (status == 'requested') {
        if (now.isBefore(startsAt)) {
          result.add('confirm');
        }
        result.add('reject');
      }

      if (status == 'confirmed' && !now.isBefore(endsAt)) {
        result.add('complete');
      }
    }

    if (role == 'client' || role == 'doctor') {
      result.add('cancel');

      if (status == 'requested' && !now.isBefore(startsAt)) {
        result.add('expire');
      }
    }

    return result;
  }
}

abstract class AppointmentGateway {
  Future<List<AppointmentSlot>> slots(String role, String? assignmentId);

  Future<List<ProfessionalAppointment>> appointments(String role);

  Future<void> publish(DateTime startsAt);

  Future<void> withdraw(String slotId);

  Future<void> book(String assignmentId, String slotId);

  Future<void> action(String id, String role, String action);
}

class AppointmentApi implements AppointmentGateway {
  final String? _uid = FirebaseAuth.instance.currentUser?.uid;

  Future<dynamic> _request(
    String method,
    String path, {
    Map<String, dynamic>? body,
    Map<String, String>? query,
  }) async {
    final user = FirebaseAuth.instance.currentUser;

    if (user == null || user.uid != _uid) {
      throw Exception('Account changed. Reopen appointments.');
    }

    final token = await user.getIdToken();

    if (token == null ||
        token.isEmpty ||
        FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Authentication unavailable.');
    }

    final uri = Uri.parse('${ApiService.baseUrl}/appointments$path')
        .replace(queryParameters: query);

    final request = http.Request(method, uri);

    request.headers.addAll({
      'Authorization': 'Bearer $token',
      'Content-Type': 'application/json',
      'Cache-Control': 'no-store',
    });

    if (body != null) {
      request.body = jsonEncode(body);
    }

    final response = await (() async {
      final streamed = await request.send();
      return http.Response.fromStream(streamed);
    })().timeout(const Duration(seconds: 30));

    if (FirebaseAuth.instance.currentUser?.uid != _uid) {
      throw Exception('Account changed.');
    }

    if (response.statusCode == 409) {
      throw Exception('Appointment state changed. Refresh before retrying.');
    }

    if (response.statusCode == 401 || response.statusCode == 403) {
      throw Exception('Appointment access unavailable.');
    }

    if (response.statusCode < 200 || response.statusCode >= 300) {
      throw Exception('Appointment request unsuccessful.');
    }

    return response.body.isEmpty ? null : jsonDecode(response.body);
  }

  @override
  Future<List<AppointmentSlot>> slots(String role, String? assignmentId) async {
    if (role == 'client' && assignmentId == null) {
      return [];
    }

    final path = role == 'doctor'
        ? '/availability/doctor'
        : '/availability/client/${Uri.encodeComponent(assignmentId!)}';

    final data = await _request('GET', path, query: {'limit': '200'}) as List;

    return data.map((item) {
      return AppointmentSlot.fromJson(Map<String, dynamic>.from(item as Map));
    }).toList();
  }

  @override
  Future<List<ProfessionalAppointment>> appointments(String role) async {
    final data =
        await _request('GET', '/$role', query: {'limit': '100'}) as List;

    return data.map((item) {
      return ProfessionalAppointment.fromJson(
        Map<String, dynamic>.from(item as Map),
      );
    }).toList();
  }

  @override
  Future<void> publish(DateTime startsAt) async {
    await _request(
      'POST',
      '/availability',
      body: {'starts_at': startsAt.toUtc().toIso8601String()},
    );
  }

  @override
  Future<void> withdraw(String slotId) async {
    await _request('DELETE', '/availability/${Uri.encodeComponent(slotId)}');
  }

  @override
  Future<void> book(String assignmentId, String slotId) async {
    await _request(
      'POST',
      '/book',
      body: {
        'assignment_id': assignmentId,
        'slot_id': slotId,
        'consent': true,
        'consultation_mode': 'messaging',
      },
    );
  }

  @override
  Future<void> action(String id, String role, String action) async {
    await _request('POST', '/${Uri.encodeComponent(id)}/$role/$action');
  }
}
